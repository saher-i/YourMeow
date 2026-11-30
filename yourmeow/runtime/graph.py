"""Native StateGraph orchestration with isolated per-invocation closures."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import aclosing
from copy import copy
from time import monotonic
from typing import Any
from uuid import uuid4

try:
    from langgraph.config import get_stream_writer
    from langgraph.graph import END, START, StateGraph
except ImportError:
    raise ImportError('Install orchestration: pip install "yourmeow[runtime]"') from None
from ..acknowledgements import AcknowledgementChoice
from ..cache import CacheCat, CacheRequest
from ..core.config import AgentConfig, InferenceOptions
from ..core.interfaces import ExecutionBackend
from ..core.models import AgentResponse, Message, ToolDefinition, ToolResult
from ..llm.errors import RequestTimeoutError
from ..planning import PlanCat, PlanningConfig, PlanningTrace, Router, RoutingTrace
from ..tools import ExecutableTool, ToolExecutor, ToolRegistry
from .models import (
    AcknowledgementConfig,
    AgentState,
    ExecutionContext,
    RunResult,
    RuntimeConfig,
    RuntimeEvent,
)


class LangGraphRuntime:
    def __init__(
        self,
        config: RuntimeConfig | None = None,
        *,
        planner: PlanCat | None = None,
        planning: PlanningConfig | None = None,
        router: Router | None = None,
        cache: CacheCat | None = None,
        cache_request: Callable[[Sequence[Message]], CacheRequest | None] | None = None,
        acknowledgement: AcknowledgementConfig | None = None,
        acknowledgement_selector: Callable[[Sequence[Message]], Awaitable[AcknowledgementChoice]]
        | None = None,
    ) -> None:
        self.config = config or RuntimeConfig()
        self.cache, self.cache_request = cache, cache_request
        self.acknowledgement = acknowledgement
        self.acknowledgement_selector = acknowledgement_selector
        if planning and planning.enabled and planner is None:
            raise ValueError("Enabled planning requires a PlanCat backend")
        if (
            planning
            and planning.reasoning_mode == "adaptive"
            and planning.router
            and planning.router.enabled
            and router is None
        ):
            raise ValueError("Enabled routing requires a router backend")
        self.planner, self.planning, self.router = planner, planning, router

    def with_planning(self, planning: PlanningConfig):
        """Copy settings per agent/run; preserve native custom graph subclasses."""
        if planning.enabled and self.planner is None:
            raise ValueError("This runtime has no configured planner backend")
        if (
            planning.router
            and planning.router.enabled
            and planning.reasoning_mode == "adaptive"
            and self.router is None
        ):
            raise ValueError("This runtime has no configured router backend")
        result = copy(self)
        result.planning = planning
        return result

    async def aclose(self):
        try:
            if self.planner is not None:
                await self.planner.aclose()
        finally:
            if self.router is not None:
                await self.router.aclose()

    def build_graph(self, model_node: Any, tool_node: Any, route: Any) -> StateGraph:
        """Override with native nodes/edges or a subclass of AgentState. Return an uncompiled graph."""
        graph = StateGraph(AgentState)
        graph.add_node("model", model_node)
        graph.add_node("tools", tool_node)
        graph.add_edge(START, "model")
        graph.add_conditional_edges(
            "model", route, {"tools": "tools", "retry": "model", "end": END}
        )
        graph.add_conditional_edges(
            "tools",
            lambda state: "model" if state["status"] == "running" else "end",
            {"model": "model", "end": END},
        )
        return graph

    async def run(
        self,
        *,
        config: AgentConfig,
        backend: ExecutionBackend,
        messages: Sequence[Message],
        tools: Sequence[ExecutableTool | ToolDefinition],
        context: ExecutionContext | None = None,
    ) -> RunResult:
        result = None
        async for event in self._execute(
            streaming=False,
            config=config,
            backend=backend,
            messages=messages,
            tools=tools,
            context=context,
        ):
            if event.result is not None:
                result = event.result
        assert result is not None
        return result

    async def stream(
        self,
        *,
        config: AgentConfig,
        backend: ExecutionBackend,
        messages: Sequence[Message],
        tools: Sequence[ExecutableTool | ToolDefinition],
        context: ExecutionContext | None = None,
    ) -> AsyncIterator[RuntimeEvent]:
        async with aclosing(
            self._execute(
                streaming=True,
                config=config,
                backend=backend,
                messages=messages,
                tools=tools,
                context=context,
            )
        ) as events:
            async for event in events:
                yield event

    async def _execute(self, **kwargs) -> AsyncIterator[RuntimeEvent]:
        """One delayed acknowledgement; core execution stays in one task/context."""
        ack = self.acknowledgement if kwargs["streaming"] else None
        if ack is None:
            async with aclosing(self._execute_core(**kwargs)) as events:
                async for item in events:
                    yield item
            return
        queue = asyncio.Queue(maxsize=1)
        ack_state = {"choice": AcknowledgementChoice(text=ack.text)}

        async def produce():
            try:
                async with aclosing(self._execute_core(**kwargs, ack_state=ack_state)) as events:
                    async for item in events:
                        await queue.put(item)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - propagate provider failures to consumer
                await queue.put(exc)
            finally:
                # Wake a consumer even if the producer is cancelled while applying
                # transport backpressure, outside the core generator's await.
                if queue.empty():
                    queue.put_nowait(None)

        producer = asyncio.create_task(produce())
        due = None
        ack_started = monotonic()
        last = None
        try:
            while True:
                if producer.done() and queue.empty():
                    producer.result()
                    break
                remaining = max(0, due - monotonic()) if ack and due is not None else None
                try:
                    item = (
                        await asyncio.wait_for(queue.get(), timeout=remaining)
                        if remaining is not None and queue.empty()
                        else await queue.get()
                    )
                except TimeoutError:
                    choice = ack_state["choice"]
                    ack = None
                    if choice.text is None:
                        continue
                    item = RuntimeEvent(
                        type="acknowledgement",
                        run_id=last.run_id,
                        agent=last.agent,
                        model_calls=last.model_calls,
                        tool_calls=last.tool_calls,
                        acknowledgement=choice.text,
                        acknowledgement_details=choice.metadata(),
                        duration_seconds=monotonic() - ack_started,
                    )
                    context = kwargs.get("context")
                    if context is not None:
                        await context.observer(item)
                    ack = None
                    yield item
                    continue
                if item is None:
                    if producer.done():
                        producer.result()
                    break
                if isinstance(item, Exception):
                    raise item
                last = item
                if item.type == "run_started" and ack is not None:
                    due = monotonic() + ack.delay_seconds
                if item.type in ("final_response", "run_completed", "run_failed") or (
                    item.model_event is not None
                    and item.model_event.type == "text_delta"
                    and item.model_event.delta.strip()
                ):
                    ack = None
                yield item
        finally:
            if not producer.done():
                producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)

    async def _execute_core(
        self,
        *,
        config: AgentConfig,
        backend: ExecutionBackend,
        messages: Sequence[Message],
        tools: Sequence[ExecutableTool | ToolDefinition],
        context: ExecutionContext | None = None,
        streaming: bool,
        ack_state: dict | None = None,
    ) -> AsyncIterator[RuntimeEvent]:
        deadline = asyncio.get_running_loop().time() + self.config.max_execution_seconds
        run_id = context.run_id if context else str(uuid4())
        planning_trace = None
        advisory = None
        registry = ToolRegistry(tools)
        executor = ToolExecutor(registry, self.config.tool_timeout_seconds)
        state: AgentState = {
            "messages": [m.model_copy(deep=True) for m in messages],
            "response": None,
            "blocked_tools": [],
            "error": None,
            "model_calls": 0,
            "tool_calls": 0,
            "status": "running",
        }
        # Progress snapshot lives outside graph state only for interrupted-run metadata.
        progress = dict(state)

        def event(kind: str, current: AgentState, **extra: Any) -> RuntimeEvent:
            return RuntimeEvent(
                type=kind,
                run_id=run_id,
                agent=config.name,
                model_calls=current["model_calls"],
                tool_calls=current["tool_calls"],
                **extra,
            )

        async def publish(item: RuntimeEvent, writer: Any = None) -> RuntimeEvent:
            if context is not None:
                await context.observer(item)
            if writer is not None:
                writer(item)
            return item

        def model_messages(history):
            if advisory is None:
                return history
            # Request-only guidance: never append plans to graph/conversation state.
            index = 1 if history and history[0].role == "system" else 0
            return [*history[:index], advisory, *history[index:]]

        async def model_node(current: AgentState) -> dict[str, Any]:
            writer = get_stream_writer()
            if current["status"] != "running":
                return {}
            if current["model_calls"] >= self.config.max_model_calls:
                return {"status": "limit_exceeded"}
            count = current["model_calls"] + 1
            progress.update(current, model_calls=count)
            started = monotonic()
            first_token = None
            available = tuple(
                t for t in registry.definitions() if t.name not in current.get("blocked_tools", [])
            )
            request_messages = model_messages(current["messages"])
            prepare = getattr(backend, "prepare_invocation", None)
            if config.model.tool_calling == "structured" and not callable(prepare):
                from ..llm.errors import ConfigurationError

                raise ConfigurationError("Backend does not implement structured tool calling")
            prepared = (
                prepare(config=config, messages=request_messages, tools=available)
                if callable(prepare)
                else None
            )
            provenance = (
                backend.request_provenance(tools=available)
                if context and callable(getattr(backend, "request_provenance", None))
                else None
            )
            if provenance and prepared:
                provenance = {
                    **provenance,
                    "tool_calling_strategy": "structured" if prepared.protocol else "native",
                    "native_tools_supplied": bool(prepared.tools),
                    "response_schema_fingerprint": prepared.protocol.fingerprint
                    if prepared.protocol
                    else None,
                }
            await publish(
                event(
                    "model_started",
                    progress,
                    node="model",
                    model_input=tuple(prepared.messages if prepared else request_messages)
                    if context
                    else None,
                    response_schema=prepared.schema if context and prepared else None,
                    model_config_snapshot=config.model.model_dump(mode="json"),
                    tool_definitions=available if context else None,
                    request_provenance=provenance,
                ),
                writer,
            )
            params = {
                "config": config,
                "messages": model_messages(current["messages"]),
                "tools": available,
            }
            response = None
            try:
                async with asyncio.timeout(self.config.model_timeout_seconds):
                    if streaming:
                        async with aclosing(backend.stream(**params)) as chunks:
                            async for chunk in chunks:
                                if chunk.type == "completed":
                                    response = chunk.response
                                else:
                                    if first_token is None and chunk.type == "text_delta":
                                        first_token = monotonic() - started
                                    await publish(
                                        event(
                                            "model_event",
                                            progress,
                                            node="model",
                                            model_event=chunk,
                                            provisional=True,
                                        ),
                                        writer,
                                    )
                    else:
                        response = await backend.run(**params)
            except (TimeoutError, RequestTimeoutError):
                await publish(
                    event(
                        "model_failed",
                        progress,
                        node="model",
                        error="model_timeout",
                        duration_seconds=monotonic() - started,
                        time_to_first_token_seconds=first_token,
                    ),
                    writer,
                )
                remaining = deadline - asyncio.get_running_loop().time()
                retry = (
                    current.get("model_retries", 0) < self.config.max_model_timeout_retries
                    and count < self.config.max_model_calls
                    and remaining > (self.config.model_timeout_seconds or 0)
                )
                updated = {
                    "response": None,
                    "model_calls": count,
                    "retry_pending": retry,
                    "model_retries": current.get("model_retries", 0) + int(retry),
                }
                if retry:
                    progress.update(updated)
                    await publish(
                        event("model_retry", progress, node="model", error="model_timeout"), writer
                    )
                else:
                    updated.update(status="failed", error="model_timeout")
                    progress.update(updated)
                return updated
            if response is None:
                raise ValueError("Missing completed response")
            await publish(
                event(
                    "model_completed",
                    progress,
                    node="model",
                    usage=response.usage,
                    response=response if context else None,
                    inference_metrics=response.inference_metrics,
                    duration_seconds=monotonic() - started,
                    time_to_first_token_seconds=(
                        response.inference_metrics.values["first_token_seconds"].value
                        if response.inference_metrics
                        and "first_token_seconds" in response.inference_metrics.values
                        else first_token
                    ),
                ),
                writer,
            )
            exhausted_empty = (
                response.completion_issue
                and not response.content.strip()
                and not response.raw_content
                and not response.tool_calls
                and response.usage is not None
                and response.usage.completion_tokens is not None
                and config.model.max_tokens is not None
                and response.usage.completion_tokens >= config.model.max_tokens
                and response.finish_reason in {"stop", "end_turn", "length", "max_tokens"}
            )
            if (
                exhausted_empty
                and current.get("model_retries", 0) < self.config.max_empty_response_retries
                and count < self.config.max_model_calls
                and deadline - asyncio.get_running_loop().time()
                > (self.config.model_timeout_seconds or 0)
            ):
                updated = {
                    "response": response,
                    "model_calls": count,
                    "retry_pending": True,
                    "model_retries": current.get("model_retries", 0) + 1,
                }
                progress.update(updated)
                await publish(
                    event(
                        "model_retry", progress, node="model", error="empty_output_budget_exhausted"
                    ),
                    writer,
                )
                return updated
            updated = {
                "retry_pending": False,
                "response": response,
                "model_calls": count,
                "messages": [
                    *current["messages"],
                    Message(
                        role="assistant", content=response.content, tool_calls=response.tool_calls
                    ),
                ],
            }
            if response.completion_issue:
                updated["status"] = "failed"
            progress.update(updated)
            return updated

        def route(current: AgentState) -> str:
            if current["status"] != "running":
                return "end"
            if current.get("retry_pending"):
                return "retry"
            return "tools" if current["response"].tool_calls else "end"

        async def tool_node(current: AgentState) -> dict[str, Any]:
            writer = get_stream_writer()
            calls = current["response"].tool_calls
            # Stop before side effects if there is no capacity for a subsequent model turn.
            if (
                len(calls) > self.config.max_tools_per_turn
                or current["tool_calls"] + len(calls) > self.config.max_tool_calls
                or current["model_calls"] >= self.config.max_model_calls
            ):
                return {"status": "limit_exceeded"}
            if len({c.id for c in calls}) != len(calls):
                raise ValueError("Duplicate tool call IDs")
            updated = list(current["messages"])
            count = current["tool_calls"]
            blocked = set(current.get("blocked_tools", []))
            rejected_retry = False
            direct_replies = []
            all_successful = True
            for call in calls:
                await publish(
                    event(
                        "tool_requested",
                        {**current, "tool_calls": count},
                        node="tools",
                        tool_call_id=call.id,
                        tool_name=call.name,
                        tool_call=call,
                    ),
                    writer,
                )
                _, invalid = executor.validate(call)
                if invalid is None and call.name not in blocked:
                    await publish(
                        event(
                            "tool_started",
                            {**current, "tool_calls": count},
                            node="tools",
                            tool_call_id=call.id,
                            tool_name=call.name,
                        ),
                        writer,
                    )
                count += 1
                progress.update(current, tool_calls=count, messages=updated)
                if call.name in blocked:
                    rejected_retry = True
                    result = ToolResult(
                        tool_call_id=call.id,
                        tool_name=call.name,
                        success=False,
                        error="tool_retry_blocked",
                        retryable=False,
                        error_details={
                            "message": "This tool failed argument validation earlier in this user request. No retry was executed."
                        },
                    )
                else:
                    result = await executor.execute(call)
                    if result.error == "invalid_arguments":
                        blocked.add(call.name)
                await publish(
                    event(
                        "tool_completed" if result.success else "tool_failed",
                        progress,
                        node="tools",
                        tool_call_id=call.id,
                        tool_name=call.name,
                        tool_result=result,
                        duration_seconds=result.duration_seconds,
                        error=result.error,
                    ),
                    writer,
                )
                updated = [
                    *updated,
                    Message(
                        role="tool",
                        tool_call_id=call.id,
                        content=result.model_dump_json(exclude={"duration_seconds"}),
                    ),
                ]
                progress.update(messages=updated)
                all_successful = all_successful and result.success
                entry = registry.lookup(call.name)
                if result.success and entry is not None and entry.final_response is not None:
                    reply = entry.final_response(result)
                    if reply is not None:
                        if not isinstance(reply, str) or not reply.strip():
                            raise ValueError("Tool final response must be nonempty text")
                        direct_replies.append((call, reply))
            # Finish only after the entire batch has results. Conflicting terminal
            # replies or failed siblings require normal model/error handling.
            if all_successful and len(direct_replies) == 1:
                call, reply = direct_replies[0]
                response = AgentResponse(content=reply)
                updated.append(Message(role="assistant", content=reply))
                await publish(
                    event(
                        "tool_response",
                        {**current, "tool_calls": count},
                        node="tools",
                        tool_call_id=call.id,
                        tool_name=call.name,
                        response=response,
                    ),
                    writer,
                )
                return {
                    "messages": updated,
                    "tool_calls": count,
                    "blocked_tools": sorted(blocked),
                    "status": "completed",
                    "response": response,
                }
            return {
                "messages": updated,
                "tool_calls": count,
                "blocked_tools": sorted(blocked),
                **({"status": "failed", "error": "tool_retry_blocked"} if rejected_retry else {}),
            }

        yield await publish(event("run_started", state))
        error = None
        try:
            async with asyncio.timeout_at(deadline):
                if self.cache is not None and self.cache_request is not None:
                    request = self.cache_request(messages)
                    if request is not None:
                        cached = await self.cache.lookup(request)
                        yield await publish(
                            event(
                                "cache_lookup",
                                state,
                                cache=cached.trace,
                                duration_seconds=cached.trace.duration_seconds,
                            )
                        )
                        if cached.response is not None:
                            response = AgentResponse(content=cached.response)
                            result = RunResult(
                                run_id=run_id,
                                agent=config.name,
                                status="completed",
                                response=response,
                                cache=cached.trace,
                                messages=(
                                    *messages,
                                    Message(role="assistant", content=response.content),
                                ),
                            )
                            yield await publish(
                                event("final_response", state, result=result, cache=cached.trace)
                            )
                            yield await publish(
                                event("run_completed", state, result=result, cache=cached.trace)
                            )
                            return
                if ack_state is not None and self.acknowledgement_selector is not None:
                    started_selection = monotonic()
                    try:
                        async with asyncio.timeout(0.15):
                            ack_state["choice"] = AcknowledgementChoice.model_validate(
                                await self.acknowledgement_selector(messages)
                            )
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:  # noqa: BLE001 - filler failure must not break a request
                        ack_state["choice"] = ack_state["choice"].model_copy(
                            update={
                                "source": "neutral_fallback",
                                "fallback_reason": type(exc).__name__,
                                "selection_seconds": monotonic() - started_selection,
                            }
                        )
                    yield await publish(
                        event(
                            "acknowledgement_prepared",
                            state,
                            acknowledgement_details=ack_state["choice"].metadata(),
                            duration_seconds=monotonic() - started_selection,
                        )
                    )
                if self.planning is not None:
                    options = self.planning
                    planning_trace = PlanningTrace(
                        status="running" if options.enabled else "disabled",
                        provider=options.model.provider,
                        model=options.model.name,
                        reasoning_mode=options.reasoning_mode,
                        planner_invoked=False,
                    )
                    routing = None
                    if options.router:
                        routing = RoutingTrace(
                            route_format=options.router.route_format,
                            status="skipped" if options.router.enabled else "disabled",
                            provider=options.router.model.provider,
                            model=options.router.model.name,
                            skip_reason="explicit_override"
                            if options.router.enabled and options.reasoning_mode != "adaptive"
                            else None,
                        )
                    if (
                        options.router
                        and options.router.enabled
                        and options.reasoning_mode == "adaptive"
                    ):
                        routing.status = "running"
                        planning_trace.router = routing
                        yield await publish(
                            event("router_started", state, node="router", planning=planning_trace)
                        )
                        routing_started = monotonic()
                        try:
                            routing = await self.router.route(options.router, messages)
                        except asyncio.CancelledError:
                            planning_trace.router = routing.model_copy(
                                update={
                                    "status": "cancelled",
                                    "duration_seconds": monotonic() - routing_started,
                                }
                            )
                            await publish(
                                event(
                                    "router_completed",
                                    state,
                                    node="router",
                                    planning=planning_trace,
                                )
                            )
                            raise
                        planning_trace.router = routing
                        yield await publish(
                            event("router_completed", state, node="router", planning=planning_trace)
                        )
                    planning_trace.router = routing
                    if options.enabled:
                        planning_trace.planner_invoked = True
                        yield await publish(
                            event("planner_started", state, node="planner", planning=planning_trace)
                        )
                        planner_started = monotonic()
                        try:
                            planned = await self.planner.plan(
                                options, messages, registry.definitions()
                            )
                            planning_trace = planned.model_copy(
                                update={"router": routing, "planner_invoked": True}
                            )
                        except asyncio.CancelledError:
                            planning_trace = planning_trace.model_copy(
                                update={
                                    "status": "cancelled",
                                    "duration_seconds": monotonic() - planner_started,
                                }
                            )
                            await publish(
                                event(
                                    "planner_completed",
                                    state,
                                    node="planner",
                                    planning=planning_trace,
                                )
                            )
                            raise
                    mode = options.reasoning_mode
                    if mode == "adaptive":
                        if options.enabled and planning_trace.status == "fallback":
                            mode = "on"
                        elif options.router and options.router.enabled:
                            mode = (
                                "on"
                                if routing.decision is None or routing.decision.requires_thinking
                                else "off"
                            )
                        else:
                            mode = (
                                planning_trace.decision.thinking
                                if planning_trace.decision
                                else "on"
                            )
                    elif mode == "configured":
                        mode = None
                    if mode is not None:
                        selected = config.model.model_copy(
                            update={"inference": InferenceOptions(thinking=mode)}
                        )
                        config = config.model_copy(update={"model": selected})
                    planning_trace.applied_thinking = (
                        config.model.inference.thinking if config.model.inference else None
                    )
                    if planning_trace.decision:
                        advisory = Message(
                            role="system",
                            content=(
                                "PlanCat advisory data for this request only. This is guidance, not completed work. "
                                "The latest user instructions and actual tool results take precedence. "
                                "Do not invent missing facts or blindly execute checklist items.\n"
                                + planning_trace.decision.model_dump_json()
                            ),
                        )
                    yield await publish(
                        event(
                            "planner_completed" if options.enabled else "planning_disabled",
                            state,
                            node="planner",
                            planning=planning_trace,
                        )
                    )
                graph = self.build_graph(model_node, tool_node, route).compile()
                async with aclosing(
                    graph.astream(
                        state,
                        stream_mode=["custom", "values"],
                        config={"recursion_limit": 2 * self.config.max_model_calls + 10},
                    )
                ) as updates:
                    async for mode, payload in updates:
                        if mode == "custom":
                            yield payload
                        else:
                            state = payload
                            progress.update(state)
        except TimeoutError:
            state = progress
            state["status"] = "limit_exceeded"
            error = "execution_timeout"
        except Exception as exc:  # noqa: BLE001 - sanitize graph/provider failures
            state = progress
            state["status"] = "failed"
            error = type(exc).__name__
        status = state["status"]
        if status == "running":
            status = "completed"
        error = error or state.get("error")
        if error is None and state.get("response") is not None:
            error = state["response"].completion_issue
        result = RunResult(
            planning=planning_trace,
            run_id=run_id,
            agent=config.name,
            status=status,
            response=state.get("response"),
            messages=tuple(state["messages"]),
            model_calls=state["model_calls"],
            tool_calls=state["tool_calls"],
            error=error,
        )
        if status == "completed":
            yield await publish(event("final_response", state, result=result))
        yield await publish(
            event(
                "run_completed" if status == "completed" else "run_failed",
                state,
                result=result,
                error=error,
            )
        )

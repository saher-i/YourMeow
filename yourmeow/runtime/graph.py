"""Native StateGraph orchestration with isolated per-invocation closures."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing
from time import monotonic
from typing import Any
from uuid import uuid4

try:
    from langgraph.config import get_stream_writer
    from langgraph.graph import END, START, StateGraph
except ImportError:
    raise ImportError('Install orchestration: pip install "yourmeow[runtime]"') from None
from ..core.config import AgentConfig
from ..core.interfaces import ExecutionBackend
from ..core.models import Message, ToolDefinition
from ..tools import ExecutableTool, ToolExecutor, ToolRegistry
from .models import AgentState, ExecutionContext, RunResult, RuntimeConfig, RuntimeEvent


class LangGraphRuntime:
    def __init__(self, config: RuntimeConfig | None = None) -> None:
        self.config = config or RuntimeConfig()

    def build_graph(self, model_node: Any, tool_node: Any, route: Any) -> StateGraph:
        """Override with native nodes/edges or a subclass of AgentState. Return an uncompiled graph."""
        graph = StateGraph(AgentState)
        graph.add_node("model", model_node)
        graph.add_node("tools", tool_node)
        graph.add_edge(START, "model")
        graph.add_conditional_edges("model", route, {"tools": "tools", "end": END})
        graph.add_edge("tools", "model")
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

    async def _execute(
        self,
        *,
        config: AgentConfig,
        backend: ExecutionBackend,
        messages: Sequence[Message],
        tools: Sequence[ExecutableTool | ToolDefinition],
        context: ExecutionContext | None = None,
        streaming: bool,
    ) -> AsyncIterator[RuntimeEvent]:
        run_id = context.run_id if context else str(uuid4())
        registry = ToolRegistry(tools)
        executor = ToolExecutor(registry, self.config.tool_timeout_seconds)
        state: AgentState = {
            "messages": [m.model_copy(deep=True) for m in messages],
            "response": None,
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
            await publish(
                event(
                    "model_started",
                    progress,
                    node="model",
                    model_input=tuple(current["messages"]) if context else None,
                    tool_definitions=tuple(registry.definitions()) if context else None,
                    request_provenance=(
                        backend.request_provenance(tools=registry.definitions())
                        if context and callable(getattr(backend, "request_provenance", None))
                        else None
                    ),
                ),
                writer,
            )
            params = {
                "config": config,
                "messages": current["messages"],
                "tools": registry.definitions(),
            }
            response = None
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
                    time_to_first_token_seconds=first_token,
                ),
                writer,
            )
            updated = {
                "response": response,
                "model_calls": count,
                "messages": [
                    *current["messages"],
                    Message(
                        role="assistant", content=response.content, tool_calls=response.tool_calls
                    ),
                ],
            }
            progress.update(updated)
            return updated

        def route(current: AgentState) -> str:
            if current["status"] != "running":
                return "end"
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
                if invalid is None:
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
                result = await executor.execute(call)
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
            return {"messages": updated, "tool_calls": count}

        graph = self.build_graph(model_node, tool_node, route).compile()
        yield await publish(event("run_started", state))
        error = None
        try:
            async with asyncio.timeout(self.config.max_execution_seconds):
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
        result = RunResult(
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

"""Composition over ExecutionBackend; no provider requests, history or persistence of its own."""

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import aclosing
from time import monotonic
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from ..core.config import AgentConfig
from ..core.interfaces import ExecutionBackend
from ..core.models import AgentResponse, Message, StreamEvent, ToolDefinition
from ..sessions.policy import fingerprint
from .memory import MemorySampler
from .models import InferenceMetrics, Measurement
from .normalization import client_metrics


class ProfileSample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0"] = "1.0"
    id: str = Field(default_factory=lambda: str(uuid4()))
    label: str
    model: dict
    context_fingerprint: str
    streaming: bool
    status: Literal["completed", "failed"]
    error: str | None = None
    metrics: InferenceMetrics
    response: AgentResponse | None = None


class ProfilingBackend:
    """Borrowed backend by default. Memory sampling is explicit and uses optional psutil."""

    def __init__(
        self,
        backend: ExecutionBackend,
        *,
        memory: bool = False,
        process_ids: tuple[int, ...] = (),
        clock: Callable[[], float] = monotonic,
        owns_backend: bool = False,
    ) -> None:
        self.backend, self.memory, self.process_ids, self.clock = (
            backend,
            memory,
            process_ids,
            clock,
        )
        self.owns_backend = owns_backend

    def prepare_invocation(self, *, config, messages, tools):
        prepare = getattr(self.backend, "prepare_invocation", None)
        if callable(prepare):
            return prepare(config=config, messages=messages, tools=tools)
        if config.model.tool_calling == "structured":
            from ..llm.errors import ConfigurationError

            raise ConfigurationError("Wrapped backend cannot prepare structured actions")
        from ..llm.structured import PreparedInvocation

        return PreparedInvocation(tuple(messages), tuple(tools))

    def request_provenance(self, *, tools):
        inspect = getattr(self.backend, "request_provenance", None)
        return inspect(tools=tools) if callable(inspect) else None

    async def _sampler(self):
        sampler = MemorySampler(self.process_ids) if self.memory else None
        if sampler:
            await sampler.start()
        return sampler

    def _metrics(self, response, started, **timings):
        # Prefer inner, more directly observable transport timings when present.
        measured = client_metrics(**timings).merged(response.inference_metrics)
        if response.usage:
            values = dict(measured.values)
            for name, value in (
                ("input_tokens", response.usage.prompt_tokens),
                ("output_tokens", response.usage.completion_tokens),
            ):
                if value is not None and name not in values:
                    values[name] = Measurement(
                        value=value, unit="tokens", source="provider_reported"
                    )
            measured = measured.model_copy(update={"values": values})
        return measured.merged(client_metrics(end_to_end_seconds=self.clock() - started))

    async def run(
        self, *, config: AgentConfig, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> AgentResponse:
        return await self._profile_call(
            self.backend.run, config=config, messages=messages, tools=tools
        )

    def supports_structured_output(self, model) -> bool:
        supports = getattr(self.backend, "supports_structured_output", None)
        return bool(
            callable(supports)
            and supports(model)
            and callable(getattr(self.backend, "run_structured", None))
        )

    async def run_structured(self, *, config, messages, schema) -> AgentResponse:
        if not self.supports_structured_output(config.model):
            raise ValueError("Wrapped backend does not support native structured output")
        return await self._profile_call(
            self.backend.run_structured, config=config, messages=messages, schema=schema
        )

    async def _profile_call(self, call, *, config, **params) -> AgentResponse:
        sampler = await self._sampler()
        started = self.clock()
        try:
            response = await call(config=config, **params)
            metrics = self._metrics(response, started)
        finally:
            memory = await sampler.close() if sampler else None
        return response.model_copy(update={"inference_metrics": metrics.merged(memory)})

    async def stream(
        self,
        *,
        config: AgentConfig,
        messages: Sequence[Message],
        tools: Sequence[ToolDefinition],
        response_schema: dict | None = None,
    ) -> AsyncIterator[StreamEvent]:
        sampler = await self._sampler()
        started = self.clock()
        first_event = first_token = first_text = first_tool = None
        try:
            source = (
                self.backend.stream_structured(
                    config=config, messages=messages, schema=response_schema
                )
                if response_schema is not None
                else self.backend.stream(config=config, messages=messages, tools=tools)
            )
            async with aclosing(source) as events:
                async for event in events:
                    now = self.clock() - started
                    first_event = now if first_event is None else first_event
                    if (event.type == "text_delta" and event.delta) or (
                        event.type == "tool_call_delta" and (event.delta or event.name_delta)
                    ):
                        first_token = now if first_token is None else first_token
                    if event.type == "text_delta" and event.delta.strip():
                        first_text = now if first_text is None else first_text
                    if event.type == "tool_call_delta":
                        first_tool = now if first_tool is None else first_tool
                    if event.type == "completed":
                        if event.response is None:
                            raise ValueError("Completed stream event requires a response")
                        metrics = self._metrics(
                            event.response,
                            started,
                            first_stream_event_seconds=first_event,
                            first_token_seconds=first_token,
                            first_visible_text_seconds=first_text,
                            first_tool_delta_seconds=first_tool,
                        )
                        if sampler:
                            metrics = metrics.merged(await sampler.close())
                            sampler = None
                        response = event.response.model_copy(update={"inference_metrics": metrics})
                        yield event.model_copy(
                            update={"response": response, "inference_metrics": metrics}
                        )
                    else:
                        yield event
        finally:
            if sampler:
                await sampler.close()

    def stream_structured(self, *, config, messages, schema):
        return self.stream(config=config, messages=messages, tools=(), response_schema=schema)

    async def aclose(self) -> None:
        if self.owns_backend:
            await self.backend.aclose()


async def profile(
    backend: ExecutionBackend,
    *,
    config: AgentConfig,
    messages: Sequence[Message],
    tools: Sequence[ToolDefinition] = (),
    streaming: bool = False,
    label: str = "request",
    memory: bool = False,
    process_ids: tuple[int, ...] = (),
    include_response: bool = False,
) -> ProfileSample:
    profiler = ProfilingBackend(backend, memory=memory, process_ids=process_ids)
    started = monotonic()
    error = None
    response = None
    try:
        if streaming:
            async with aclosing(
                profiler.stream(config=config, messages=messages, tools=tools)
            ) as events:
                async for event in events:
                    if event.type == "completed":
                        response = event.response
            if response is None:
                raise ValueError("Stream ended without a completed event")
        else:
            response = await profiler.run(config=config, messages=messages, tools=tools)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - preserve category, not confidential provider exception
        error = type(exc).__name__
    return ProfileSample(
        label=label,
        model=config.model.model_dump(mode="json"),
        context_fingerprint=fingerprint(
            {
                "messages": [m.model_dump(mode="json") for m in messages],
                "tools": [t.model_dump(mode="json") for t in tools],
            }
        ),
        streaming=streaming,
        status="failed" if error else "completed",
        error=error,
        metrics=response.inference_metrics
        if response and response.inference_metrics
        else client_metrics(end_to_end_seconds=monotonic() - started),
        response=response if include_response else None,
    )

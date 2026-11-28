"""Optional LiteLLM execution adapter. No replay after observable stream output."""

import asyncio
import logging
import sys
from collections.abc import AsyncIterator, Sequence
from time import monotonic
from typing import Any

from ..core.config import AgentConfig
from ..core.models import AgentResponse, Message, StreamEvent, ToolDefinition
from ..inference.capabilities import CapabilityResolver
from ..inference.models import InferenceMetrics
from ..inference.normalization import client_metrics, provider_metrics
from ..llm.errors import (
    InvalidResponseError,
    LLMError,
    ProviderUnavailableError,
    RateLimitError,
    RequestTimeoutError,
    translate,
)
from ..llm.normalization import get, message_dict, normalize, tool_call, usage
from ..llm.providers import resolve


class LiteLLMBackend:
    """One bounded retry by default. Logger metadata is opt-in; payloads are never logged."""

    def __init__(
        self,
        *,
        max_retries: int = 1,
        retry_delay: float = 0.25,
        logger: logging.Logger | None = None,
    ) -> None:
        if not 0 <= max_retries <= 3 or retry_delay < 0:
            raise ValueError("max_retries must be 0..3 and retry_delay nonnegative")
        try:
            import litellm
        except ImportError:
            raise ImportError('Install YourMeow LLM support: pip install "yourmeow[llm]"') from None
        self._llm = litellm
        self._max_retries = max_retries
        self._retry_delay = retry_delay
        self._logger = logger
        self._closed = False
        self._capabilities = CapabilityResolver()

    def _params(
        self, config: AgentConfig, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> dict[str, Any]:
        if self._closed:
            raise RuntimeError("Backend is closed")
        result = resolve(config.model)
        result["messages"] = [message_dict(m) for m in messages]
        if tools:
            result["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in tools
            ]
        return result

    def request_provenance(self, *, tools: Sequence[ToolDefinition]) -> dict[str, Any]:
        """Safe SDK-boundary facts, not a claim about unobserved provider defaults."""
        return {
            "boundary": "litellm.acompletion",
            "tools_enabled": bool(tools),
            "tool_choice_supplied": False,
            "tool_choice": None,
            "provider_effective_tool_choice": None,
        }

    def _log(
        self,
        config: AgentConfig,
        started: float,
        first: float | None,
        response: AgentResponse | None,
        error: str | None = None,
    ) -> None:
        if self._logger:
            self._logger.info(
                "yourmeow.llm.request",
                extra={
                    "llm_metadata": {
                        "agent": config.name,
                        "provider": config.model.provider,
                        "configured_model": config.model.name,
                        "duration_seconds": monotonic() - started,
                        "time_to_first_token": first,
                        "model": response.model if response else None,
                        "finish_reason": response.finish_reason if response else None,
                        "usage": response.usage.model_dump()
                        if response and response.usage
                        else None,
                        "error_category": error,
                    }
                },
            )

    def _retryable(self, error: LLMError, attempt: int) -> bool:
        return attempt < self._max_retries and isinstance(
            error, (ProviderUnavailableError, RateLimitError, RequestTimeoutError)
        )

    @staticmethod
    def supports_structured_output(model) -> bool:
        """Verified API capability, not a guarantee of semantic correctness."""
        return model.provider in {"lmstudio", "lm_studio"}

    async def run_structured(self, *, config, messages, schema):
        return await self.run(config=config, messages=messages, tools=(), response_schema=schema)

    async def run(
        self,
        *,
        config: AgentConfig,
        messages: Sequence[Message],
        tools: Sequence[ToolDefinition],
        response_schema: dict | None = None,
    ) -> AgentResponse:
        started = monotonic()
        await self._capabilities.validate(config.model)
        params = self._params(config, messages, tools)
        if response_schema is not None:
            if not self.supports_structured_output(config.model):
                from ..llm.errors import ConfigurationError

                raise ConfigurationError(
                    "Schema-constrained output is not verified for this provider"
                )
            params["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "structured_response",
                    "strict": True,
                    "schema": response_schema,
                },
            }
        for attempt in range(self._max_retries + 1):
            error = None
            try:
                raw = await self._llm.acompletion(**params)
                response = normalize(raw)
                metrics = (
                    (response.inference_metrics or InferenceMetrics())
                    .merged(
                        InferenceMetrics(
                            requested_thinking=config.model.inference.thinking
                            if config.model.inference
                            else None
                        )
                    )
                    .merged(client_metrics(end_to_end_seconds=monotonic() - started))
                )
                response = response.model_copy(update={"inference_metrics": metrics})
                self._log(config, started, None, response)
                return response
            except LLMError:
                raise
            except Exception as exc:  # noqa: BLE001 - normalize the transport boundary
                error = translate(exc)
            if not self._retryable(error, attempt):
                self._log(config, started, None, None, type(error).__name__)
                raise error from None
            await asyncio.sleep(self._retry_delay * (2**attempt))
        raise AssertionError("unreachable")

    async def stream(
        self, *, config: AgentConfig, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> AsyncIterator[StreamEvent]:
        started = monotonic()
        await self._capabilities.validate(config.model)
        params = self._params(config, messages, tools)
        params.update(stream=True, stream_options={"include_usage": True})
        emitted = False
        first = None
        first_event = first_token = first_visible = first_tool = None
        for attempt in range(self._max_retries + 1):
            provider_stream = None
            text: list[str] = []
            calls: dict[int, dict[str, Any]] = {}
            finish = None
            tokens = None
            model = None
            error = None
            metrics = InferenceMetrics(
                requested_thinking=config.model.inference.thinking
                if config.model.inference
                else None
            )
            try:
                provider_stream = await self._llm.acompletion(**params)
                async for chunk in provider_stream:
                    now = monotonic() - started
                    first_event = now if first_event is None else first_event
                    if (
                        get(chunk, "usage") is not None
                        or get(chunk, "stats")
                        or get(chunk, "eval_duration") is not None
                    ):
                        metrics = metrics.merged(provider_metrics(chunk))
                    model = get(chunk, "model") or model
                    raw_usage = get(chunk, "usage")
                    if raw_usage is not None:
                        tokens = usage(raw_usage)
                        emitted = True
                        yield StreamEvent(type="usage", usage=tokens)
                    choices = get(chunk, "choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    finish = get(choice, "finish_reason") or finish
                    delta = get(choice, "delta") or {}
                    content = get(delta, "content")
                    if first_token is None and (
                        content
                        or get(delta, "reasoning_content")
                        or get(delta, "reasoning")
                        or any(
                            get(get(part, "function") or {}, "name")
                            or get(get(part, "function") or {}, "arguments")
                            for part in get(delta, "tool_calls") or []
                        )
                    ):
                        first_token = now
                    if content:
                        text.append(content)
                        first = first if first is not None else monotonic() - started
                        if first_visible is None and content.strip():
                            first_visible = now
                        emitted = True
                        yield StreamEvent(type="text_delta", delta=content)
                    for part in get(delta, "tool_calls") or []:
                        first_tool = now if first_tool is None else first_tool
                        index = get(part, "index")
                        if not isinstance(index, int) or index < 0:
                            raise InvalidResponseError("Stream tool call has no valid index.")
                        call = calls.setdefault(
                            index, {"id": "", "function": {"name": "", "arguments": ""}}
                        )
                        fn = get(part, "function") or {}
                        ident, name, args = (
                            get(part, "id") or "",
                            get(fn, "name") or "",
                            get(fn, "arguments") or "",
                        )
                        call["id"] += ident
                        call["function"]["name"] += name
                        call["function"]["arguments"] += args
                        emitted = True
                        yield StreamEvent(
                            type="tool_call_delta",
                            index=index,
                            id_delta=ident,
                            name_delta=name,
                            delta=args,
                        )
                if finish is None:
                    raise InvalidResponseError("Provider stream ended without a finish reason.")
                completed = tuple(tool_call(c) for _, c in sorted(calls.items()))
                for index, call in zip(sorted(calls), completed):
                    emitted = True
                    yield StreamEvent(type="tool_call_completed", index=index, tool_call=call)
                response = AgentResponse(
                    content="".join(text),
                    tool_calls=completed,
                    finish_reason=finish,
                    usage=tokens,
                    model=model,
                    inference_metrics=metrics.merged(
                        client_metrics(
                            end_to_end_seconds=monotonic() - started,
                            first_stream_event_seconds=first_event,
                            first_token_seconds=first_token,
                            first_visible_text_seconds=first_visible,
                            first_tool_delta_seconds=first_tool,
                        )
                    ),
                )
                self._log(config, started, first, response)
                yield StreamEvent(type="completed", response=response)
                return
            except LLMError:
                raise
            except Exception as exc:  # noqa: BLE001 - normalize the transport boundary
                error = translate(exc)
            finally:
                if provider_stream is not None:
                    unwinding = sys.exc_info()[0] is not None
                    try:
                        await provider_stream.aclose()
                    except Exception as close_exc:  # noqa: BLE001 - sanitize cleanup failures
                        if not unwinding and error is None:
                            raise translate(close_exc) from None
            if emitted or not self._retryable(error, attempt):
                self._log(config, started, first, None, type(error).__name__)
                raise error from None
            await asyncio.sleep(self._retry_delay * (2**attempt))

    async def aclose(self) -> None:
        """Prevent further calls; LiteLLM owns its shared transport pool."""
        self._closed = True

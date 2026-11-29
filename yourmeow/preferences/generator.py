"""One model-only completion. This module cannot receive executable tools or a runtime."""

import asyncio
from ipaddress import ip_address
from time import monotonic

from ..core.config import AgentConfig, ModelConfig
from ..core.interfaces import ExecutionBackend
from ..core.models import AgentResponse, Message, ToolDefinition
from ..sessions.models import now
from ..sessions.policy import fingerprint
from .models import CandidateResponse, PreferenceExample


class RemoteInferenceConsentRequired(ValueError):
    """Non-loopback/non-local requests require explicit acknowledgement."""


def requires_remote_acknowledgement(model: ModelConfig) -> bool:
    if model.provider not in {"mock", "ollama", "ollama_chat", "lmstudio", "lm_studio", "mlxserve"}:
        return True
    if model.base_url is None:
        return False
    hostname = model.base_url.host.strip("[]").lower()
    if hostname == "localhost":
        return False
    try:
        return not ip_address(hostname).is_loopback
    except ValueError:
        return True


def context_fingerprint(
    messages: tuple[Message, ...],
    tools: tuple[ToolDefinition, ...],
    response_schema: dict | None = None,
) -> str:
    payload = {
        "messages": [m.model_dump(mode="json") for m in messages],
        "tools": [t.model_dump(mode="json") for t in tools],
    }
    if response_schema is not None:
        payload["response_schema"] = response_schema
    return fingerprint(payload)


def validate_context(messages: tuple[Message, ...], tools: tuple[ToolDefinition, ...]) -> None:
    if not messages or not any(m.role == "user" for m in messages):
        raise ValueError("Context must contain a user message")
    pending: set[str] = set()
    for message in messages:
        if message.role == "tool":
            if message.tool_call_id not in pending:
                raise ValueError("Tool history must match an earlier assistant tool request")
            pending.remove(message.tool_call_id)
        else:
            if pending:
                raise ValueError("Complete all recorded tool results before invoking the model")
            if message.tool_calls:
                if message.role != "assistant" or len({t.id for t in message.tool_calls}) != len(
                    message.tool_calls
                ):
                    raise ValueError("Invalid assistant tool-call history")
                pending = {t.id for t in message.tool_calls}
    if pending:
        raise ValueError("Context contains an incomplete tool batch")
    if len({t.name for t in tools}) != len(tools):
        raise ValueError("Tool names must be unique")


class CandidateGenerator:
    async def generate(
        self, example: PreferenceExample, candidate: CandidateResponse, backend: ExecutionBackend
    ) -> CandidateResponse:
        messages = tuple(m.model_copy(deep=True) for m in example.messages)
        tools = tuple(t.model_copy(deep=True) for t in example.tools)
        started = monotonic()
        result = candidate.model_copy(deep=True)
        try:
            validate_context(messages, tools)
            if (
                context_fingerprint(messages, tools, example.response_schema)
                != example.context_fingerprint
                or candidate.context_fingerprint != example.context_fingerprint
            ):
                raise ValueError("context_fingerprint_mismatch")
            async with asyncio.timeout(candidate.requested_model.request_timeout or 120):
                config = AgentConfig(
                    name=example.agent_name,
                    version=example.agent_version,
                    model=candidate.requested_model,
                )
                if example.response_schema is not None:
                    from ..llm.structured import ActionProtocol

                    method = getattr(backend, "run_structured", None)
                    if not callable(method):
                        raise ValueError("Backend cannot reproduce the recorded structured request")
                    response = await method(
                        config=config, messages=messages, schema=example.response_schema
                    )
                    protocol = ActionProtocol(tools)
                    protocol.schema = example.response_schema
                    response = protocol.decode(response)
                else:
                    response = await backend.run(config=config, messages=messages, tools=tools)
            if not isinstance(response, AgentResponse):
                raise TypeError("Backend must return a normalized AgentResponse")
            if (
                context_fingerprint(messages, tools, example.response_schema)
                != example.context_fingerprint
            ):
                raise ValueError("Backend mutated the shared input context")
            result.response = response
            issue = (
                response.completion_issue
                if (
                    example.response_schema is not None
                    or candidate.requested_model.tool_calling == "structured"
                )
                else None
            )
            result.status = "failed" if issue else "completed"
            result.error = issue
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - never retain raw SDK messages
            result.status = "failed"
            result.error = type(exc).__name__
        result.duration_seconds = monotonic() - started
        result.finished_at = now()
        return result

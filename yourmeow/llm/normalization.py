"""Normalize transport objects and validate tool JSON without leaking payloads."""

import json
from typing import Any

from pydantic import ValidationError

from ..core.models import AgentResponse, Message, TokenUsage, ToolCallRequest
from ..inference.normalization import provider_metrics
from .errors import InvalidResponseError, MalformedToolArgumentsError


def get(obj: Any, key: str, default: Any = None) -> Any:
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def tool_call(raw: Any) -> ToolCallRequest:
    fn = get(raw, "function", {})
    args = get(fn, "arguments")
    try:
        if isinstance(args, str):
            args = json.loads(args, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(args, dict):
            raise TypeError()
        return ToolCallRequest(id=get(raw, "id"), name=get(fn, "name"), arguments=args)
    except (ValueError, TypeError, ValidationError):
        raise MalformedToolArgumentsError(
            "Tool call requires an ID, name and valid JSON object arguments."
        ) from None


def usage(raw: Any) -> TokenUsage | None:
    if raw is None:
        return None
    return TokenUsage(**{key: get(raw, key) for key in TokenUsage.model_fields})


def normalize(raw: Any) -> AgentResponse:
    try:
        choices = get(raw, "choices")
        if not choices:
            raise InvalidResponseError("Provider returned no response choices.")
        choice = choices[0]
        message = get(choice, "message")
        if message is None:
            raise InvalidResponseError("Provider returned no message.")
        return AgentResponse(
            content=get(message, "content") or "",
            tool_calls=tuple(tool_call(t) for t in (get(message, "tool_calls") or [])),
            finish_reason=get(choice, "finish_reason") or "unknown",
            usage=usage(get(raw, "usage")),
            model=get(raw, "model"),
            inference_metrics=provider_metrics(raw),
        )
    except (ValidationError, TypeError, AttributeError):
        raise InvalidResponseError("Invalid normalized provider response.") from None


def message_dict(message: Message) -> dict[str, Any]:
    result: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_call_id:
        result["tool_call_id"] = message.tool_call_id
    if message.tool_calls:
        result["tool_calls"] = [
            {
                "id": t.id,
                "type": "function",
                "function": {"name": t.name, "arguments": json.dumps(t.arguments)},
            }
            for t in message.tool_calls
        ]
    return result

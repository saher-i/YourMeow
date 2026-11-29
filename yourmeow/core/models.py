"""Normalized public data; no provider SDK types."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from ..inference.models import InferenceMetrics
from .config import NonEmpty


class ToolCallRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    id: NonEmpty
    name: NonEmpty
    arguments: dict[str, JsonValue]


class TokenUsage(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class RequestProvenance(BaseModel):
    """Content-free request facts. Unknown provider behavior remains None."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    tool_calling_strategy: Literal["native", "structured"] = "native"
    response_schema_fingerprint: str | None = None
    native_tools_supplied: bool | None = None
    boundary: Literal["litellm.acompletion", "custom_backend"]
    tools_enabled: bool
    tool_choice_supplied: bool
    tool_choice: Literal["auto", "none", "required"] | None = None
    provider_effective_tool_choice: Literal["auto", "none", "required"] | None = None


class Message(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: str
    tool_calls: tuple[ToolCallRequest, ...] = ()
    tool_call_id: str | None = None


class AgentResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    content: str
    raw_content: str | None = None
    structured_error: Literal["invalid_structured_action"] | None = None
    structured_error_details: dict[str, JsonValue] | None = None
    finish_reason: str = "stop"
    tool_calls: tuple[ToolCallRequest, ...] = ()
    usage: TokenUsage | None = None
    model: str | None = None
    inference_metrics: InferenceMetrics | None = None

    @property
    def completion_issue(self) -> str | None:
        """Transport completion is distinct from producing a usable answer."""
        if self.structured_error is not None:
            return self.structured_error
        if self.finish_reason == "invalid_action":
            return "invalid_structured_action"
        if self.finish_reason in {"length", "max_tokens"}:
            return "output_budget_exhausted"
        if not self.content.strip() and not self.tool_calls:
            return "empty_model_response"
        return None


class StreamEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    type: Literal["text_delta", "tool_call_delta", "tool_call_completed", "usage", "completed"]
    delta: str = ""
    index: int | None = None
    id_delta: str = ""
    name_delta: str = ""
    tool_call: ToolCallRequest | None = None
    usage: TokenUsage | None = None
    response: AgentResponse | None = None
    inference_metrics: InferenceMetrics | None = None


class ToolDefinition(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    name: NonEmpty
    description: str
    input_schema: dict[str, JsonValue] = Field(default_factory=lambda: {"type": "object"})


class ToolResult(BaseModel):
    tool_call_id: str
    tool_name: str
    success: bool
    output: JsonValue = None
    error: str | None = None
    duration_seconds: float = 0
    retryable: bool | None = None
    error_details: JsonValue = None

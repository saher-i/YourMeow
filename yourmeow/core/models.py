"""Normalized public data; no provider SDK types."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from .config import NonEmpty


class Message(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: str


class AgentResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    content: str
    finish_reason: str = "stop"


class StreamEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    type: Literal["text_delta", "completed"]
    delta: str = ""
    response: AgentResponse | None = None


class ToolDefinition(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    name: NonEmpty
    description: str
    input_schema: dict[str, JsonValue] = Field(default_factory=lambda: {"type": "object"})

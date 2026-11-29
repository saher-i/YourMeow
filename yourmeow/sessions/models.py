"""Versioned provider-independent execution records. All timestamps are UTC."""

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from ..core.models import (
    AgentResponse,
    Message,
    RequestProvenance,
    TokenUsage,
    ToolDefinition,
    ToolResult,
)
from ..inference.models import InferenceMetrics


def now() -> datetime:
    return datetime.now(UTC)


def identifier() -> str:
    return str(uuid4())


Status = Literal["running", "completed", "failed", "cancelled", "limit_exceeded", "interrupted"]
Mode = Literal["off", "metadata", "full"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    schema_version: Literal["1.0"] = "1.0"
    id: str = Field(default_factory=identifier, min_length=1)

    @model_validator(mode="after")
    def utc_timestamps(self):
        for name in type(self).model_fields:
            value = getattr(self, name)
            if isinstance(value, datetime):
                object.__setattr__(self, name, value.astimezone(UTC))
        return self


class Session(Record):
    agent_id: str = Field(min_length=1, max_length=100)
    agent_name: str
    title: str = Field(default="Untitled conversation", min_length=1, max_length=200)
    created_at: AwareDatetime = Field(default_factory=now)
    updated_at: AwareDatetime = Field(default_factory=now)
    status: Literal["active", "archived"] = "active"
    recording_mode: Mode = "off"
    policy: dict = Field(default_factory=dict)
    restorable: bool = False
    content_redacted: bool = False
    metadata: dict = Field(default_factory=dict)


class Task(Record):
    session_id: str
    objective: str | None = None
    constraints: dict | None = None
    status: Literal["open", "completed", "cancelled"] = "open"
    created_at: AwareDatetime = Field(default_factory=now)
    completed_at: AwareDatetime | None = None
    expected_outcome: str | None = None
    actual_outcome: str | None = None


class Turn(Record):
    session_id: str
    task_id: str | None = None
    run_id: str
    sequence: int = Field(ge=1)
    user_message: str | None = None
    final_response: AgentResponse | None = None
    status: Status = "running"
    created_at: AwareDatetime = Field(default_factory=now)


class Run(Record):
    planning: dict | None = None
    session_id: str
    turn_id: str
    agent_id: str
    agent_version: str
    model_config_snapshot: dict = Field(default_factory=dict)
    runtime_config: dict = Field(default_factory=dict)
    prompt_fingerprint: str
    tool_fingerprints: dict[str, str] = Field(default_factory=dict)
    started_at: AwareDatetime = Field(default_factory=now)
    finished_at: AwareDatetime | None = None
    status: Status = "running"
    model_calls: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    duration_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    usage: TokenUsage | None = None
    usage_complete: bool = False
    error: str | None = None
    recording_status: Literal["recording", "complete", "partial", "failed"] = "recording"


class ModelInvocation(Record):
    run_id: str
    sequence: int = Field(ge=1)
    provider: str
    requested_model: str
    actual_model: str | None = None
    finish_reason: str | None = None
    prompt_fingerprint: str | None = None
    tool_fingerprints: dict[str, str] = Field(default_factory=dict)
    response_schema: dict | None = None
    request_provenance: RequestProvenance | None = None
    inference_metrics: InferenceMetrics | None = None
    messages: tuple[Message, ...] | None = None
    tool_definitions: tuple[ToolDefinition, ...] | None = None
    response: AgentResponse | None = None
    status: Status = "running"
    started_at: AwareDatetime = Field(default_factory=now)
    finished_at: AwareDatetime | None = None
    duration_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    time_to_first_token_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    usage: TokenUsage | None = None
    error: str | None = None


class ToolExecution(Record):
    run_id: str
    invocation_id: str
    tool_call_id: str
    tool_name: str
    arguments: dict | None = None
    result: ToolResult | None = None
    status: Status = "running"
    started_at: AwareDatetime = Field(default_factory=now)
    finished_at: AwareDatetime | None = None
    duration_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    error: str | None = None


class RecordedEvent(Record):
    run_id: str
    sequence: int = Field(ge=1)
    type: str
    timestamp: AwareDatetime = Field(default_factory=now)
    node: str | None = None
    invocation_id: str | None = None
    tool_execution_id: str | None = None
    payload: dict = Field(default_factory=dict)


RECORD_TYPES = {
    "sessions": Session,
    "tasks": Task,
    "turns": Turn,
    "runs": Run,
    "model_invocations": ModelInvocation,
    "tool_executions": ToolExecution,
    "runtime_events": RecordedEvent,
}

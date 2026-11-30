"""Runtime contracts without importing LangGraph."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, TypedDict
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from ..cache.models import CacheTrace
from ..core.config import AgentConfig
from ..core.interfaces import ExecutionBackend
from ..core.models import (
    AgentResponse,
    Message,
    RequestProvenance,
    StreamEvent,
    TokenUsage,
    ToolCallRequest,
    ToolDefinition,
    ToolResult,
)
from ..inference.models import InferenceMetrics
from ..planning.models import PlanningTrace


class AcknowledgementConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    text: str = Field(min_length=1, max_length=200)
    delay_seconds: float = Field(default=1, gt=0, allow_inf_nan=False)


class RuntimeConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    model_timeout_seconds: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    max_model_timeout_retries: int = Field(default=0, ge=0, le=1)
    max_empty_response_retries: int = Field(default=0, ge=0, le=1)
    max_model_calls: int = Field(default=10, ge=1)
    max_tool_calls: int = Field(default=20, ge=0)
    max_tools_per_turn: int = Field(default=5, ge=1)
    max_execution_seconds: float = Field(default=60, gt=0, allow_inf_nan=False)
    tool_timeout_seconds: float = Field(default=10, gt=0, allow_inf_nan=False)


class AgentState(TypedDict, total=False):
    messages: list[Message]
    model_retries: int
    retry_pending: bool
    blocked_tools: list[str]
    error: str | None
    response: AgentResponse | None
    model_calls: int
    tool_calls: int
    status: Literal["running", "completed", "limit_exceeded", "failed"]


class RunResult(BaseModel):
    cache: CacheTrace | None = None
    planning: PlanningTrace | None = None
    run_id: str
    agent: str
    status: Literal["completed", "limit_exceeded", "failed"]
    response: AgentResponse | None = None
    messages: tuple[Message, ...] = ()
    model_calls: int = 0
    tool_calls: int = 0
    error: str | None = None


class RuntimeEvent(BaseModel):
    type: Literal[
        "run_started",
        "cache_lookup",
        "acknowledgement",
        "acknowledgement_prepared",
        "router_started",
        "router_completed",
        "planning_disabled",
        "planner_started",
        "planner_completed",
        "model_started",
        "model_completed",
        "model_failed",
        "model_retry",
        "model_event",
        "tool_requested",
        "tool_started",
        "tool_completed",
        "tool_failed",
        "tool_response",
        "final_response",
        "run_completed",
        "run_failed",
    ]
    cache: CacheTrace | None = None
    acknowledgement: str | None = None
    acknowledgement_details: dict | None = None
    planning: PlanningTrace | None = None
    model_config_snapshot: dict | None = None
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    run_id: str
    agent: str
    response_schema: dict | None = None
    model_input: tuple[Message, ...] | None = None
    tool_definitions: tuple[ToolDefinition, ...] | None = None
    request_provenance: RequestProvenance | None = None
    response: AgentResponse | None = None
    inference_metrics: InferenceMetrics | None = None
    time_to_first_token_seconds: float | None = None
    node: str | None = None
    model_calls: int = 0
    tool_calls: int = 0
    tool_call_id: str | None = None
    tool_name: str | None = None
    tool_call: ToolCallRequest | None = None
    tool_result: ToolResult | None = None
    duration_seconds: float | None = None
    error: str | None = None
    model_event: StreamEvent | None = None
    usage: TokenUsage | None = None
    provisional: bool = False
    result: RunResult | None = None


class ExecutionObserver(Protocol):
    async def __call__(self, event: RuntimeEvent) -> None: ...


@dataclass(frozen=True)
class ExecutionContext:
    """Optional observer and caller-assigned run identity; no storage dependencies."""

    run_id: str
    observer: ExecutionObserver


class AgentRuntime(Protocol):
    async def run(
        self,
        *,
        config: AgentConfig,
        backend: ExecutionBackend,
        messages: Sequence[Message],
        tools: Sequence[Any],
        context: ExecutionContext | None = None,
    ) -> RunResult: ...
    def stream(
        self,
        *,
        config: AgentConfig,
        backend: ExecutionBackend,
        messages: Sequence[Message],
        tools: Sequence[Any],
        context: ExecutionContext | None = None,
    ) -> AsyncIterator[RuntimeEvent]: ...

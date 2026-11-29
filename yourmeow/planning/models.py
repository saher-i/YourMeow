"""Optional, provider-neutral upfront planning contracts."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_serializer,
    model_validator,
)

from ..core.config import ModelConfig
from ..core.models import TokenUsage
from ..inference.models import InferenceMetrics

Brief = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class RouterDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    requires_thinking: bool


class NamedRouteDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    route: Literal["thinking_on", "thinking_off", "other"]


class RouterConfig(BaseModel):
    route_format: Literal["named_routes"] = "named_routes"
    thinking_on_description: Brief = (
        "Requests where additional deliberation is likely to improve correctness: interacting "
        "constraints, dependent calculations, evaluating trade-offs or coordinating multiple steps."
    )
    thinking_off_description: Brief = (
        "Requests adequately handled directly: greetings, factual questions, straightforward "
        "calculations with known inputs, simple operations or clarification of missing information."
    )
    model_config = ConfigDict(frozen=True, extra="forbid")
    enabled: bool = False
    model: ModelConfig
    fallback_models: tuple[ModelConfig, ...] = Field(default=(), max_length=3)
    timeout_seconds: float = Field(default=15, gt=0, allow_inf_nan=False)


class RouterAttempt(BaseModel):
    provider: str
    model: str
    status: str
    fallback_reason: str | None = None
    duration_seconds: float | None = None
    usage: TokenUsage | None = None


class RoutingTrace(BaseModel):
    attempts: list[RouterAttempt] = Field(default_factory=list)
    route_format: Literal["boolean", "named_routes"] = "boolean"
    selected_route: str | None = None
    # Optional legacy metadata remains readable; no classifier inference implementation is retained.
    implementation: Literal["generative", "classifier"] = "generative"
    classifier_config_snapshot: dict | None = None
    predicted_label: str | None = None
    thinking_probability: float | None = None
    no_thinking_probability: float | None = None
    prediction_score: float | None = None
    scores_calibrated: bool = False
    threshold_applied: bool = False
    confidence_threshold: float | None = None
    device: str | None = None
    initialization_seconds: float | None = None
    prediction_seconds: float | None = None
    forward_seconds: float | None = None
    model_reused: bool | None = None
    context_mode: str | None = None
    context_truncated: bool | None = None
    input_token_count: int | None = None
    original_input_tokens: int | None = None
    input_text: str | None = None
    model_config = ConfigDict(extra="forbid")
    status: Literal[
        "running", "completed", "fallback", "cancelled", "disabled", "interrupted", "skipped"
    ]
    provider: str
    model: str
    actual_model: str | None = None
    decision: RouterDecision | None = None
    skip_reason: Literal["explicit_override"] | None = None
    fallback_reason: str | None = None
    duration_seconds: float | None = None
    usage: TokenUsage | None = None
    inference_metrics: InferenceMetrics | None = None
    output_text: str | None = None
    output_format: str = "prompt_validation"
    prompt_fingerprint: str | None = None
    model_config_snapshot: dict | None = None

    @model_serializer(mode="wrap")
    def serialize_trace(self, handler):
        data = handler(self)
        if self.implementation != "classifier":
            # Read old records without writing obsolete classifier fields into new runs.
            for key in (
                "classifier_config_snapshot",
                "predicted_label",
                "thinking_probability",
                "no_thinking_probability",
                "prediction_score",
                "scores_calibrated",
                "threshold_applied",
                "confidence_threshold",
                "device",
                "initialization_seconds",
                "prediction_seconds",
                "forward_seconds",
                "model_reused",
                "context_mode",
                "context_truncated",
                "input_token_count",
                "original_input_tokens",
            ):
                data.pop(key, None)
        return data


class PlanningConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    router: RouterConfig | None = None
    enabled: bool = False
    reasoning_mode: Literal["adaptive", "on", "off", "configured"] = "off"
    model: ModelConfig
    timeout_seconds: float = Field(default=30, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def adaptive_requires_planner(self):
        components = self.enabled or (self.router is not None and self.router.enabled)
        if self.reasoning_mode == "adaptive" and not components:
            raise ValueError("Adaptive reasoning requires a router or PlanCat")
        if self.reasoning_mode == "configured" and components:
            raise ValueError("Configured mode requires both adaptive components disabled")
        return self


class PlanDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    complexity: Literal["simple", "moderate", "complex"]
    thinking: Literal["off", "on"]
    justification: Brief
    checklist: list[Brief] = Field(max_length=6)
    constraints: list[Brief] = Field(max_length=8)
    missing_information: list[Brief] = Field(max_length=6)


class PlanningTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: str = "1.0"
    status: Literal[
        "running", "routing", "skipped", "completed", "fallback", "cancelled", "disabled"
    ]
    router: RoutingTrace | None = None
    planner_invoked: bool | None = None
    provider: str
    model: str
    actual_model: str | None = None
    output_text: str | None = None
    output_format: str = "prompt_validation"
    finish_reason: str | None = None
    prompt_fingerprint: str | None = None
    model_config_snapshot: dict | None = None
    reasoning_mode: Literal["adaptive", "on", "off", "configured"]
    applied_thinking: Literal["on", "off"] | None = None
    decision: PlanDecision | None = None
    fallback_reason: str | None = None
    duration_seconds: float | None = None
    usage: TokenUsage | None = None
    inference_metrics: InferenceMetrics | None = None

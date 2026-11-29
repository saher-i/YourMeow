"""Versioned invocation-level preference records; no SDK or Studio dependencies."""

from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from ..core.config import ModelConfig
from ..core.models import AgentResponse, Message, ToolDefinition
from ..sessions.models import Record, now
from ..sessions.policy import RecordingPolicy

QualityTag = Literal[
    "correctness",
    "instruction_following",
    "context_grounding",
    "tool_selection",
    "tool_argument_accuracy",
    "completeness",
    "clarity",
    "conciseness",
    "safety",
    "hallucination",
    "appropriate_clarification",
]
Outcome = Literal["preferred", "tie", "neither", "skip"]


class PreferenceDataset(Record):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    agent_filter: str | None = None
    policy: RecordingPolicy = Field(default_factory=lambda: RecordingPolicy(mode="full"))
    synthetic: bool = False
    created_at: AwareDatetime = Field(default_factory=now)
    updated_at: AwareDatetime = Field(default_factory=now)


class PreferenceExample(Record):
    dataset_id: str
    agent_id: str
    agent_name: str
    agent_version: str = "0.1.0"
    messages: tuple[Message, ...] = Field(min_length=1)
    tools: tuple[ToolDefinition, ...] = ()
    context_fingerprint: str
    response_schema: dict | None = None
    source: Literal["custom", "recorded"]
    source_session_id: str | None = None
    source_turn_id: str | None = None
    source_run_id: str | None = None
    source_invocation_id: str | None = None
    policy: RecordingPolicy
    created_at: AwareDatetime = Field(default_factory=now)

    @model_validator(mode="after")
    def source_references(self):
        refs = (
            self.source_session_id,
            self.source_turn_id,
            self.source_run_id,
            self.source_invocation_id,
        )
        if self.source == "recorded" and not all(refs):
            raise ValueError("Recorded context requires complete source references")
        if self.source == "custom" and any(refs):
            raise ValueError("Custom context cannot claim recorded provenance")
        return self


class CandidateResponse(Record):
    example_id: str
    source: Literal["generated", "recorded"] = "generated"
    requested_model: ModelConfig
    source_invocation_id: str | None = None
    context_fingerprint: str
    status: Literal["pending", "generating", "completed", "failed", "cancelled"] = "pending"
    response: AgentResponse | None = None
    duration_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    error: str | None = None
    content_redacted: bool = False
    created_at: AwareDatetime = Field(default_factory=now)
    finished_at: AwareDatetime | None = None


class PreferenceComparison(Record):
    dataset_id: str
    example_id: str
    candidate_ids: tuple[str, str]
    display_order: tuple[str, str]
    blind: bool = True
    status: Literal["pending", "generating", "completed", "failed", "cancelled"] = "pending"
    equivalence: Literal["canonical_inputs"] = "canonical_inputs"
    created_at: AwareDatetime = Field(default_factory=now)

    @model_validator(mode="after")
    def order_is_permutation(self):
        if len(set(self.candidate_ids)) != 2 or set(self.candidate_ids) != set(self.display_order):
            raise ValueError("Display order must contain both distinct candidate IDs")
        return self


class LabelRevision(Record):
    revision: int = Field(ge=1)
    review_blind: bool = True
    outcome: Outcome
    chosen_candidate_id: str | None = None
    rejected_candidate_id: str | None = None
    reason: str | None = None
    tags: tuple[QualityTag, ...] = ()
    timestamp: AwareDatetime = Field(default_factory=now)


class PreferenceLabel(Record):
    comparison_id: str
    outcome: Outcome
    chosen_candidate_id: str | None = None
    rejected_candidate_id: str | None = None
    label_source: Literal["human", "ai"] = "human"
    review_blind: bool = True
    synthetic: bool = False
    judge_model: str | None = None
    judge_prompt_fingerprint: str | None = None
    judge_version: str | None = None
    reason: str | None = Field(default=None, max_length=4000)
    tags: tuple[QualityTag, ...] = ()
    revision: int = Field(default=1, ge=1)
    history: tuple[LabelRevision, ...] = ()
    created_at: AwareDatetime = Field(default_factory=now)
    updated_at: AwareDatetime = Field(default_factory=now)

    @model_validator(mode="after")
    def orientation(self):
        if self.outcome == "preferred":
            if (
                not self.chosen_candidate_id
                or not self.rejected_candidate_id
                or self.chosen_candidate_id == self.rejected_candidate_id
            ):
                raise ValueError("A strict preference requires two distinct candidate IDs")
        elif self.chosen_candidate_id or self.rejected_candidate_id:
            raise ValueError("Only strict preferences have chosen/rejected IDs")
        if self.label_source == "human" and any(
            (self.judge_model, self.judge_prompt_fingerprint, self.judge_version)
        ):
            raise ValueError("Human annotations cannot claim AI judge provenance")
        return self


PREFERENCE_TYPES = {
    "preference_datasets": PreferenceDataset,
    "preference_examples": PreferenceExample,
    "preference_candidates": CandidateResponse,
    "preference_comparisons": PreferenceComparison,
    "preference_labels": PreferenceLabel,
}

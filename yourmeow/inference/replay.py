"""Independent model-only decisions on immutable retained contexts; never agent execution."""

from collections.abc import Awaitable, Callable, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..core.config import AgentConfig, InferenceOptions, ModelConfig
from ..core.interfaces import ExecutionBackend
from ..core.models import Message, ToolDefinition
from ..preferences.generator import (
    context_fingerprint,
    requires_remote_acknowledgement,
    validate_context,
)
from .profiler import ProfileSample, profile


class ReplayCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str = Field(min_length=1)
    source: dict
    source_model: ModelConfig
    messages: tuple[Message, ...]
    tools: tuple[ToolDefinition, ...]
    context_fingerprint: str
    observed_input_tokens: int = Field(gt=0)
    expectations: dict

    @model_validator(mode="after")
    def complete_context(self):
        validate_context(self.messages, self.tools)
        if context_fingerprint(self.messages, self.tools) != self.context_fingerprint:
            raise ValueError("Retained context fingerprint mismatch")
        if not self.expectations:
            raise ValueError("Define expectations before comparing modes")
        return self


class ReplayResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str
    thinking: Literal["off", "on"]
    context_fingerprint: str
    outcome: Literal["usable", "unusable", "failed"]
    issue: str | None = None
    sample: ProfileSample
    observed_context_fits: bool | None = None


def validate_cases(
    cases: Sequence[ReplayCase],
    *,
    config: AgentConfig,
    context_window: int,
    token_margin: int = 256,
) -> None:
    """Admission only; safe before an excluded warmup or any model requests."""
    if not cases or len({case.id for case in cases}) != len(cases):
        raise ValueError("Use nonempty cases with unique IDs")
    if context_window <= 0 or token_margin < 0 or config.model.max_tokens is None:
        raise ValueError("Supply a positive known context window and output budget")
    if requires_remote_acknowledgement(config.model):
        raise ValueError("Replay evaluation permits local inference only")
    for case in cases:
        validate_context(case.messages, case.tools)
        if context_fingerprint(case.messages, case.tools) != case.context_fingerprint:
            raise ValueError("Retained replay context changed before execution")
        if (case.source_model.provider, case.source_model.name) != (
            config.model.provider,
            config.model.name,
        ):
            raise ValueError("Historical input counts require the same provider/model")
        if case.observed_input_tokens + config.model.max_tokens + token_margin > context_window:
            raise ValueError(
                "Retained input plus output reservation exceeds the context budget; no truncation"
            )


async def replay_pairs(
    backend: ExecutionBackend,
    cases: Sequence[ReplayCase],
    *,
    config: AgentConfig,
    context_window: int,
    token_margin: int = 256,
    memory: bool = False,
    on_result: Callable[[ReplayResult], Awaitable[None]] | None = None,
) -> list[ReplayResult]:
    """Two sequential independent requests per case, alternating order. No retries or warmups.

    Historical measured input counts plus a stated margin provide admission guidance,
    not an exact tokenizer proof. Observed current counts are checked independently.
    The caller must verify that the same model/engine is available and run an excluded warmup.
    """
    cases = tuple(case.model_copy(deep=True) for case in cases)
    validate_cases(cases, config=config, context_window=context_window, token_margin=token_margin)
    results = []
    for index, case in enumerate(cases):
        for thinking in ("off", "on") if index % 2 == 0 else ("on", "off"):
            selected = config.model_copy(
                update={
                    "model": config.model.model_copy(
                        update={"inference": InferenceOptions(thinking=thinking)}
                    )
                }
            )
            sample = await profile(
                backend,
                config=selected,
                messages=tuple(m.model_copy(deep=True) for m in case.messages),
                tools=tuple(t.model_copy(deep=True) for t in case.tools),
                streaming=True,
                memory=memory,
                include_response=True,
                label=case.id,
            )
            if sample.context_fingerprint != case.context_fingerprint:
                raise ValueError("Replay changed retained model input")
            issue = sample.error
            observed_fits = None
            if sample.response is not None:
                issue = sample.response.completion_issue
                tokens = sample.response.usage.prompt_tokens if sample.response.usage else None
                if tokens is not None:
                    observed_fits = tokens + selected.model.max_tokens <= context_window
                    if not observed_fits:
                        issue = "observed_context_budget_exceeded"
            result = ReplayResult(
                case_id=case.id,
                thinking=thinking,
                context_fingerprint=sample.context_fingerprint,
                outcome="failed"
                if sample.status == "failed"
                else "unusable"
                if issue
                else "usable",
                issue=issue,
                sample=sample,
                observed_context_fits=observed_fits,
            )
            results.append(result)
            if on_result:
                await on_result(result)
    return results

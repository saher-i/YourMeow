"""Content-free measurements. Unknown metrics are absent, never fabricated zeroes."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MetricName = Literal[
    "end_to_end_seconds",
    "classification_seconds",
    "first_stream_event_seconds",
    "first_token_seconds",
    "first_visible_text_seconds",
    "first_tool_delta_seconds",
    "provider_ttft_seconds",
    "prefill_seconds",
    "prefill_tokens_per_second",
    "decode_seconds",
    "decode_tokens_per_second",
    "generation_seconds",
    "generation_tokens_per_second",
    "model_load_seconds",
    "queue_seconds",
    "input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "cached_input_tokens",
    "cache_hits",
    "client_rss_bytes",
    "sampled_peak_client_rss_bytes",
    "observed_processes_rss_bytes",
    "sampled_peak_observed_processes_rss_bytes",
    "system_available_bytes",
    "minimum_system_available_bytes",
    "system_swap_used_bytes",
    "gpu_memory_bytes",
    "provider_peak_memory_bytes",
]


class Measurement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    value: float = Field(ge=0, allow_inf_nan=False)
    unit: Literal["seconds", "tokens", "tokens/s", "bytes", "count"]
    source: Literal["client_measured", "provider_reported", "estimated"]


class InferenceMetrics(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    schema_version: Literal["1.0"] = "1.0"
    requested_thinking: Literal["off", "on"] | None = None
    values: dict[MetricName, Measurement] = Field(default_factory=dict)
    thinking_observation: Literal[
        "unverified", "reasoning_tokens_zero", "reasoning_tokens_observed"
    ] = "unverified"

    def merged(self, other: "InferenceMetrics | None") -> "InferenceMetrics":
        if other is None:
            return self
        return InferenceMetrics(
            requested_thinking=other.requested_thinking or self.requested_thinking,
            values={**self.values, **other.values},
            thinking_observation=other.thinking_observation
            if other.thinking_observation != "unverified"
            else self.thinking_observation,
        )

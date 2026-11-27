"""Allowlisted numeric provider metadata; never retain hidden reasoning or raw payloads."""

import math
from typing import Any

from .models import InferenceMetrics, Measurement


def get(value: Any, key: str, default=None):
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def provider_metrics(raw: Any) -> InferenceMetrics:
    values = {}

    def add(key, value, unit, scale=1):
        if number(value):
            values[key] = Measurement(value=value * scale, unit=unit, source="provider_reported")

    usage = get(raw, "usage")
    for key, source in (("input_tokens", "prompt_tokens"), ("output_tokens", "completion_tokens")):
        add(key, get(usage, source), "tokens")
    add(
        "reasoning_tokens",
        get(get(usage, "completion_tokens_details"), "reasoning_tokens"),
        "tokens",
    )
    add("cached_input_tokens", get(get(usage, "prompt_tokens_details"), "cached_tokens"), "tokens")
    stats = get(raw, "stats")
    for name, source in (
        ("provider_ttft_seconds", "time_to_first_token"),
        ("generation_seconds", "generation_time"),
        ("prefill_seconds", "prefill_duration_seconds"),
        ("decode_seconds", "decode_duration_seconds"),
        ("model_load_seconds", "model_load_time_seconds"),
        ("queue_seconds", "queue_time_seconds"),
    ):
        add(name, get(stats, source), "seconds")
    add("generation_tokens_per_second", get(stats, "tokens_per_second"), "tokens/s")
    add("provider_peak_memory_bytes", get(stats, "peak_memory_usage_bytes"), "bytes")
    # Ollama native nanosecond timings are only used if actually present on the response.
    for name, source in (
        ("prefill_seconds", "prompt_eval_duration"),
        ("decode_seconds", "eval_duration"),
        ("model_load_seconds", "load_duration"),
    ):
        add(name, get(raw, source), "seconds", 1e-9)
    add("input_tokens", get(raw, "prompt_eval_count"), "tokens")
    add("output_tokens", get(raw, "eval_count"), "tokens")
    for output, count, duration in (
        ("prefill_tokens_per_second", "input_tokens", "prefill_seconds"),
        ("decode_tokens_per_second", "output_tokens", "decode_seconds"),
    ):
        if count in values and duration in values and values[duration].value > 0:
            values[output] = Measurement(
                value=values[count].value / values[duration].value,
                unit="tokens/s",
                source="estimated",
            )
    reasoning = values.get("reasoning_tokens")
    return InferenceMetrics(
        values=values,
        thinking_observation="unverified"
        if reasoning is None
        else "reasoning_tokens_observed"
        if reasoning.value
        else "reasoning_tokens_zero",
    )


def client_metrics(**seconds: float | None) -> InferenceMetrics:
    return InferenceMetrics(
        values={
            k: Measurement(value=v, unit="seconds", source="client_measured")
            for k, v in seconds.items()
            if v is not None
        }
    )

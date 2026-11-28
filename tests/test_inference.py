"""Deterministic profiling boundaries; no inference server or credentials."""

import asyncio
from contextlib import aclosing

import pytest
from pydantic import ValidationError

from yourmeow import AgentConfig, AgentResponse, InferenceOptions, Message, ModelConfig, StreamEvent
from yourmeow.inference import ProfilingBackend, profile
from yourmeow.inference.benchmark import BenchmarkCase, aggregate, run_benchmark
from yourmeow.inference.capabilities import CapabilityResolver, from_catalog
from yourmeow.inference.normalization import provider_metrics
from yourmeow.llm.errors import CapabilityError


class Backend:
    def __init__(self):
        self.closed = False
        self.stream_closed = False

    async def run(self, **kwargs):
        return AgentResponse(content=kwargs["messages"][-1].content)

    async def stream(self, **kwargs):
        try:
            yield StreamEvent(type="text_delta", delta=" ")
            yield StreamEvent(type="text_delta", delta="hello")
            yield StreamEvent(type="completed", response=AgentResponse(content=" hello"))
        finally:
            self.stream_closed = True

    async def aclose(self):
        self.closed = True


def config():
    return AgentConfig(name="Notebook", model=ModelConfig(provider="mock", name="fixture"))


async def test_profile_stream_timing_and_borrowed_lifecycle():
    backend = Backend()
    ticks = iter([0, 0.1, 0.2, 0.3, 0.4])
    profiler = ProfilingBackend(backend, clock=lambda: next(ticks))
    events = [e async for e in profiler.stream(config=config(), messages=[], tools=[])]
    metrics = events[-1].response.inference_metrics.values
    assert metrics["first_stream_event_seconds"].value == 0.1
    assert metrics["first_visible_text_seconds"].value == 0.2
    assert metrics["end_to_end_seconds"].value == 0.4
    assert "prefill_seconds" not in metrics
    assert backend.stream_closed
    await profiler.aclose()
    assert not backend.closed
    await ProfilingBackend(backend, owns_backend=True).aclose()
    assert backend.closed


async def test_early_close_and_cancellation_close_inner_stream():
    backend = Backend()
    async with aclosing(
        ProfilingBackend(backend).stream(config=config(), messages=[], tools=[])
    ) as stream:
        await anext(stream)
    assert backend.stream_closed

    class Waiting(Backend):
        async def stream(self, **kwargs):
            try:
                await asyncio.Event().wait()
                yield  # pragma: no cover
            finally:
                self.stream_closed = True

    waiting = Waiting()
    task = asyncio.create_task(profile(waiting, config=config(), messages=[], streaming=True))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert waiting.stream_closed


async def test_concurrent_samples_are_isolated_and_failure_sanitized():
    backend = Backend()
    samples = await asyncio.gather(
        *[
            profile(
                backend,
                config=config(),
                messages=[Message(role="user", content=str(i))],
                include_response=True,
            )
            for i in range(3)
        ]
    )
    assert len({s.id for s in samples}) == 3
    assert len({s.context_fingerprint for s in samples}) == 3
    assert [s.response.content for s in samples] == ["0", "1", "2"]

    class Broken(Backend):
        async def run(self, **kwargs):
            raise TimeoutError("secret credential")

    sample = await profile(Broken(), config=config(), messages=[])
    assert sample.status == "failed"
    assert sample.error == "TimeoutError"
    assert "secret credential" not in sample.model_dump_json()


def test_provider_allowlist_and_missing_metrics():
    metrics = provider_metrics(
        {
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 4,
                "completion_tokens_details": {"reasoning_tokens": 0},
            },
            "eval_duration": 2_000_000_000,
            "reasoning_content": "never retain",
            "authorization": "secret",
        }
    )
    assert metrics.values["decode_tokens_per_second"].value == 2
    assert metrics.values["decode_tokens_per_second"].source == "estimated"
    assert metrics.thinking_observation == "reasoning_tokens_zero"
    assert "never retain" not in metrics.model_dump_json()
    assert provider_metrics({}).values == {}
    assert provider_metrics({"stats": {"time_to_first_token": float("nan")}}).values == {}
    with pytest.raises(ValidationError):
        InferenceOptions(thinking="automatic")


async def test_benchmark_warmups_quantiles_and_missing_usage():
    rows = []

    async def observe(sample, warmup):
        rows.append(warmup)

    result = await run_benchmark(
        Backend(),
        [BenchmarkCase(name="short", config=config(), messages=())],
        warmups=1,
        repeats=3,
        concurrency=2,
        on_sample=observe,
    )
    assert rows.count(True) == 1 and rows.count(False) == 3
    assert result["groups"]["short"]["samples"] == 3
    assert result["aggregate_output_tokens_per_second"] is None
    assert aggregate([])["metrics"] == {}
    with pytest.raises(ValueError):
        await run_benchmark(Backend(), [], repeats=0)


async def test_capability_checks_are_explicit_and_provider_scoped():
    resolver = CapabilityResolver()
    await resolver.validate(ModelConfig(provider="openai", name="fixture"))
    with pytest.raises(CapabilityError):
        await resolver.validate(
            ModelConfig(
                provider="openai", name="fixture", inference=InferenceOptions(thinking="off")
            )
        )
    capability = from_catalog(
        {
            "format": "mlx",
            "capabilities": {"reasoning": {"allowed_options": ["off", "on"], "default": "on"}},
        }
    )
    assert capability.thinking_modes == ("off", "on")
    assert capability.context_length is None


async def test_discovery_cache_unsupported_mode_and_explicit_mapping(monkeypatch):
    httpx = pytest.importorskip("httpx")
    from yourmeow.llm.providers import resolve

    requests = []
    original = httpx.AsyncClient

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "key": "fixture",
                        "capabilities": {
                            "reasoning": {"allowed_options": ["off", "on"], "default": "on"}
                        },
                    }
                ]
            },
        )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(handler)),
    )
    resolver = CapabilityResolver()
    model = ModelConfig(
        provider="lmstudio", name="fixture", inference=InferenceOptions(thinking="off")
    )
    await resolver.validate(model)
    await resolver.validate(model)
    assert len(requests) == 1
    assert resolve(model)["extra_body"]["reasoning_effort"] == "none"
    assert "extra_body" not in resolve(model.model_copy(update={"inference": None}))


async def test_transport_metrics_discard_reasoning_and_measure_stream(monkeypatch):
    pytest.importorskip("litellm")
    from yourmeow.backends.litellm import LiteLLMBackend

    backend = LiteLLMBackend(max_retries=0)

    async def complete(**kwargs):
        async def chunks():
            yield {"choices": [{"delta": {"role": "assistant"}}]}
            yield {"choices": [{"delta": {"reasoning_content": "hidden secret"}}]}
            yield {
                "choices": [{"delta": {"content": "hello"}, "finish_reason": "stop"}],
                "usage": {
                    "prompt_tokens": 4,
                    "completion_tokens": 3,
                    "completion_tokens_details": {"reasoning_tokens": 2},
                },
            }

        return chunks()

    monkeypatch.setattr(backend._llm, "acompletion", complete)
    cfg = AgentConfig(name="Notebook", model=ModelConfig(provider="lmstudio", name="fixture"))
    events = [e async for e in backend.stream(config=cfg, messages=[], tools=[])]
    final = events[-1].response
    assert final.content == "hello"
    assert "hidden secret" not in final.model_dump_json()
    assert final.inference_metrics.values["reasoning_tokens"].value == 2
    values = final.inference_metrics.values
    assert values["first_stream_event_seconds"].value <= values["first_token_seconds"].value
    assert values["first_token_seconds"].value <= values["first_visible_text_seconds"].value
    await backend.aclose()


def test_requested_thinking_is_distinct_from_observed_metrics_and_survives_merge():
    from yourmeow.inference.models import InferenceMetrics
    from yourmeow.inference.normalization import client_metrics

    metrics = (
        InferenceMetrics(requested_thinking="off")
        .merged(provider_metrics({"usage": {"completion_tokens_details": {"reasoning_tokens": 5}}}))
        .merged(client_metrics(end_to_end_seconds=1))
    )
    assert metrics.requested_thinking == "off"
    assert metrics.thinking_observation == "reasoning_tokens_observed"
    assert metrics.values["reasoning_tokens"].value == 5
    assert InferenceMetrics.model_validate({"values": {}}).requested_thinking is None


def test_preference_output_identity_does_not_treat_inference_settings_as_response_diversity():
    from yourmeow.inference.models import InferenceMetrics
    from yourmeow.preferences.export import output_identity

    left = AgentResponse(
        content="Same answer", inference_metrics=InferenceMetrics(requested_thinking="off")
    )
    right = AgentResponse(
        content="Same answer", inference_metrics=InferenceMetrics(requested_thinking="on")
    )
    assert output_identity(left) == output_identity(right)

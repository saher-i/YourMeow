import asyncio
from contextlib import aclosing

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("jsonschema")

from yourmeow import (
    AgentConfig,
    AgentResponse,
    Message,
    MockBackend,
    ModelConfig,
    StreamEvent,
    YourMeow,
)
from yourmeow.cache import CacheCat, CacheEntry, CacheRequest, CacheStore
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime.models import AcknowledgementConfig, ExecutionContext, RuntimeConfig

CONFIG = AgentConfig(name="Notebook", model=ModelConfig(provider="mock", name="echo"))


class Slow(MockBackend):
    def __init__(self, delay=0.04, first_text=False):
        self.delay, self.first_text, self.closed = delay, first_text, False

    async def stream(self, **kwargs):
        try:
            if self.first_text:
                yield StreamEvent(type="text_delta", delta="Actual draft")
            await asyncio.sleep(self.delay)
            yield StreamEvent(type="completed", response=AgentResponse(content="Final answer"))
        finally:
            self.closed = True


async def collect(runtime, backend=None):
    return [
        e
        async for e in runtime.stream(
            config=CONFIG,
            backend=backend or MockBackend(),
            messages=[Message(role="user", content="Hello")],
            tools=(),
        )
    ]


async def test_generic_cached_run_skips_all_models(tmp_path):
    cache = CacheCat(CacheStore(tmp_path / "cache.sqlite3"))
    await cache.seed(
        [
            CacheEntry(
                scope="notebook",
                request="Hello",
                response="Reviewed",
                review_status="approved",
                reviewed_by="test",
                provenance="fixture",
            )
        ]
    )

    class Never(MockBackend):
        async def run(self, **kwargs):
            pytest.fail("Cache hit must not invoke inference")

        async def stream(self, **kwargs):
            pytest.fail("Cache hit must not invoke streaming inference")
            yield

    runtime = LangGraphRuntime(
        cache=cache,
        cache_request=lambda messages: CacheRequest(scope="notebook", text=messages[-1].content),
        acknowledgement=AcknowledgementConfig(text="Wait", delay_seconds=0.05),
    )
    events = await collect(runtime, Never())
    assert [e.type for e in events] == [
        "run_started",
        "cache_lookup",
        "final_response",
        "run_completed",
    ]
    result = events[-1].result
    assert result.model_calls == result.tool_calls == 0 and result.response.usage is None
    assert result.response.model is None and result.response.content == "Reviewed"
    assert result.messages[-1].role == "assistant"
    agent = YourMeow(config=CONFIG, backend=Never(), runtime=runtime)
    assert (await agent.run("Hello")).response.content == "Reviewed"


async def test_delayed_ack_once_records_separately():
    recorded = []

    async def observe(event):
        recorded.append(event)

    runtime = LangGraphRuntime(
        acknowledgement=AcknowledgementConfig(text="Hmm, let me think.", delay_seconds=0.01)
    )
    events = [
        e
        async for e in runtime.stream(
            config=CONFIG,
            backend=Slow(),
            messages=[Message(role="user", content="Offer")],
            tools=(),
            context=ExecutionContext(run_id="fixture", observer=observe),
        )
    ]
    assert len([e for e in events if e.type == "acknowledgement"]) == 1
    assert len([e for e in recorded if e.type == "acknowledgement"]) == 1
    assert events[-1].result.response.content == "Final answer"
    assert all("Hmm" not in m.content for m in events[-1].result.messages)


@pytest.mark.parametrize("backend", [Slow(delay=0), Slow(first_text=True)])
async def test_fast_or_visible_output_suppresses_ack(backend):
    events = await collect(
        LangGraphRuntime(acknowledgement=AcknowledgementConfig(text="Wait", delay_seconds=0.02)),
        backend,
    )
    assert not any(e.type == "acknowledgement" for e in events)


async def test_ack_cancel_cleans_stream_and_no_final():
    backend = Slow(delay=10)
    runtime = LangGraphRuntime(
        acknowledgement=AcknowledgementConfig(text="Wait", delay_seconds=0.01)
    )
    events = runtime.stream(
        config=CONFIG, backend=backend, messages=[Message(role="user", content="go")], tools=()
    )
    async with aclosing(events):
        async for event in events:
            if event.type == "acknowledgement":
                break
    assert backend.closed


async def test_cancel_before_ack():
    backend = Slow(delay=10)
    runtime = LangGraphRuntime(acknowledgement=AcknowledgementConfig(text="Wait", delay_seconds=1))
    task = asyncio.create_task(collect(runtime, backend))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert backend.closed


async def test_ack_not_a_retry_and_deadline_remains():
    events = await collect(
        LangGraphRuntime(
            RuntimeConfig(max_execution_seconds=0.03),
            acknowledgement=AcknowledgementConfig(text="Wait", delay_seconds=0.01),
        ),
        Slow(delay=10),
    )
    assert len([e for e in events if e.type == "acknowledgement"]) == 1
    assert events[-1].result.error == "execution_timeout"


async def test_ack_once_across_tool_rounds_and_concurrent_requests():
    from tests.test_runtime import Script, add, call

    class SlowTools(Script):
        async def run(self, **kwargs):
            await asyncio.sleep(0.02)
            return await super().run(**kwargs)

    runtime = LangGraphRuntime(
        acknowledgement=AcknowledgementConfig(text="Wait", delay_seconds=0.005)
    )

    async def one():
        backend = SlowTools(
            [
                AgentResponse(content="Provisional", tool_calls=(call(),)),
                AgentResponse(content="Done"),
            ]
        )
        return [
            e
            async for e in runtime.stream(
                config=CONFIG,
                backend=backend,
                messages=[Message(role="user", content="go")],
                tools=(add,),
            )
        ]

    a, b = await asyncio.gather(one(), one())
    for events in (a, b):
        assert sum(e.type == "acknowledgement" for e in events) == 1
        assert events[-1].result.model_calls == 2 and events[-1].result.tool_calls == 1
    assert a[0].run_id != b[0].run_id


async def test_studio_shared_resource_lifetime():
    from contextlib import asynccontextmanager

    pytest.importorskip("fastapi")
    from yourmeow.studio import Studio

    seen = []

    @asynccontextmanager
    async def resources():
        seen.append("open")
        try:
            yield
        finally:
            seen.append("closed")

    studio = Studio(resources=resources)
    async with studio.app.router.lifespan_context(studio.app):
        assert seen == ["open"]
    assert seen == ["open", "closed"]


async def test_ack_once_across_same_settings_timeout_retry():
    class Retry(Slow):
        def __init__(self):
            self.inputs = []

        async def stream(self, **kwargs):
            self.inputs.append(kwargs)
            if len(self.inputs) == 1:
                await asyncio.sleep(10)
            yield StreamEvent(type="completed", response=AgentResponse(content="Retried answer"))

    backend = Retry()
    runtime = LangGraphRuntime(
        RuntimeConfig(
            max_execution_seconds=1, model_timeout_seconds=0.03, max_model_timeout_retries=1
        ),
        acknowledgement=AcknowledgementConfig(text="Wait", delay_seconds=0.005),
    )
    events = await collect(runtime, backend)
    assert events[-1].result.response.content == "Retried answer"
    assert sum(e.type == "acknowledgement" for e in events) == 1
    assert sum(e.type == "model_retry" for e in events) == 1
    assert backend.inputs[0] == backend.inputs[1]

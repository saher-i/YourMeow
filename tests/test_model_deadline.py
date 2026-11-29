"""Total invocation deadline, shared recovery allowance and truthful failure records."""

import asyncio

import pytest

from tests.test_planning import Script
from yourmeow import AgentConfig, AgentResponse, InferenceOptions, Message, ModelConfig, TokenUsage
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime.models import RuntimeConfig


class SlowFirst(Script):
    def __init__(self):
        super().__init__([AgentResponse(content="Done")])
        self.closed = False

    async def run(self, **request):
        if not self.requests:
            self.requests.append(request)
            try:
                await asyncio.sleep(10)
            finally:
                self.closed = True
        return await super().run(**request)


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("thinking", ["on", "off"])
async def test_total_timeout_then_same_settings_retry(streaming, thinking):
    backend = SlowFirst()
    runtime = LangGraphRuntime(
        RuntimeConfig(model_timeout_seconds=0.02, max_model_timeout_retries=1)
    )
    params = {
        "config": AgentConfig(
            name="Generic",
            model=ModelConfig(
                provider="mock", name="fixture", inference=InferenceOptions(thinking=thinking)
            ),
        ),
        "backend": backend,
        "tools": (),
        "messages": [Message(role="user", content="hello")],
    }
    events = [e async for e in runtime.stream(**params)] if streaming else []
    result = events[-1].result if streaming else await runtime.run(**params)
    assert result.status == "completed" and result.model_calls == 2
    assert backend.closed and backend.requests[0] == backend.requests[1]
    if streaming:
        assert [e.error for e in events if e.type == "model_failed"] == ["model_timeout"]
        assert sum(e.type == "model_retry" for e in events) == 1


async def test_budget_retry_and_timeout_share_one_allowance():
    class ExhaustThenSlow(Script):
        async def run(self, **request):
            if not self.requests:
                return await super().run(**request)
            self.requests.append(request)
            await asyncio.sleep(10)

    backend = ExhaustThenSlow([AgentResponse(content="", usage=TokenUsage(completion_tokens=64))])
    events = [
        e
        async for e in LangGraphRuntime(
            RuntimeConfig(
                model_timeout_seconds=0.02,
                max_model_timeout_retries=1,
                max_empty_response_retries=1,
            )
        ).stream(
            config=AgentConfig(
                name="Generic", model=ModelConfig(provider="mock", name="fixture", max_tokens=64)
            ),
            backend=backend,
            tools=(),
            messages=[Message(role="user", content="hello")],
        )
    ]
    assert events[-1].result.status == "failed" and events[-1].result.error == "model_timeout"
    assert len(backend.requests) == 2 and sum(e.type == "model_retry" for e in events) == 1
    assert not any(m.role == "assistant" for m in events[-1].result.messages)


async def test_cancellation_stops_without_retry():
    backend = SlowFirst()
    task = asyncio.create_task(
        LangGraphRuntime(RuntimeConfig(model_timeout_seconds=1, max_model_timeout_retries=1)).run(
            config=AgentConfig(name="Generic", model=ModelConfig(provider="mock", name="fixture")),
            backend=backend,
            tools=(),
            messages=[],
        )
    )
    await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(backend.requests) == 1 and backend.closed


@pytest.mark.parametrize("mode", ["full", "metadata"])
async def test_timeout_attempt_recorded_without_fabricated_response(mode, tmp_path):
    from yourmeow import YourMeow
    from yourmeow.sessions import RecordingPolicy, SessionService
    from yourmeow.sessions.sqlite import SQLiteRepository

    service = SessionService(SQLiteRepository(tmp_path / "deadline.sqlite3"))
    handle = await service.create("generic", "Generic", policy=RecordingPolicy(mode=mode))
    agent = YourMeow(
        config=AgentConfig(name="Generic", model=ModelConfig(provider="mock", name="fixture")),
        backend=SlowFirst(),
        runtime=LangGraphRuntime(
            RuntimeConfig(model_timeout_seconds=0.02, max_model_timeout_retries=1)
        ),
    )
    result = await service.execution(handle, agent, "private-fixture").run()
    invocations = await service.repository.list("model_invocations", parent_id=result.run_id)
    invocations.sort(key=lambda item: item.sequence)
    assert [i.status for i in invocations] == ["failed", "completed"]
    assert invocations[0].error == "model_timeout" and invocations[0].response is None
    assert invocations[0].usage is None
    assert (invocations[0].messages is not None) == (mode == "full")
    await service.aclose()


async def test_timeout_does_not_repeat_already_executed_tool():
    from yourmeow import ToolCallRequest
    from yourmeow.tools import tool

    calls = []

    @tool
    def operation() -> str:
        """Record a test operation."""
        calls.append(True)
        return "done"

    class ToolThenSlow(Script):
        async def run(self, **request):
            if len(self.requests) == 1:
                self.requests.append(request)
                await asyncio.sleep(10)
            return await super().run(**request)

    backend = ToolThenSlow(
        [
            AgentResponse(
                content="", tool_calls=(ToolCallRequest(id="c", name="operation", arguments={}),)
            ),
            AgentResponse(content="done"),
        ]
    )
    result = await LangGraphRuntime(
        RuntimeConfig(model_timeout_seconds=0.02, max_model_timeout_retries=1)
    ).run(
        config=AgentConfig(name="Generic", model=ModelConfig(provider="mock", name="fixture")),
        backend=backend,
        tools=[operation],
        messages=[],
    )
    assert result.status == "completed" and result.model_calls == 3
    assert calls == [True] and backend.requests[1] == backend.requests[2]


async def test_retry_not_started_without_full_attempt_time_remaining():
    backend = SlowFirst()
    result = await LangGraphRuntime(
        RuntimeConfig(
            max_execution_seconds=0.06, model_timeout_seconds=0.04, max_model_timeout_retries=1
        )
    ).run(
        config=AgentConfig(name="Generic", model=ModelConfig(provider="mock", name="fixture")),
        backend=backend,
        tools=(),
        messages=[],
    )
    assert len(backend.requests) == 1 and result.status == "failed"


async def test_streaming_activity_does_not_reset_total_deadline():
    from yourmeow import StreamEvent

    class Continuous(Script):
        async def stream(self, **request):
            self.requests.append(request)
            try:
                while True:
                    yield StreamEvent(type="text_delta", delta="draft")
                    await asyncio.sleep(0.005)
            finally:
                self.closed = True

    backend = Continuous([])
    events = [
        e
        async for e in LangGraphRuntime(RuntimeConfig(model_timeout_seconds=0.03)).stream(
            config=AgentConfig(name="Generic", model=ModelConfig(provider="mock", name="fixture")),
            backend=backend,
            tools=(),
            messages=[],
        )
    ]
    assert backend.closed and events[-1].result.error == "model_timeout"
    assert any(e.type == "model_event" for e in events)
    assert not any(e.type == "final_response" for e in events)

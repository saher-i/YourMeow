"""Sequential distinct-model fallback, without tools or changes to executor defaults."""

import asyncio

import pytest

from tests.test_planning import Script
from tests.test_reasoning_router import routed
from yourmeow import AgentResponse, Message, ModelConfig
from yourmeow.planning import ReasoningRouter, RouterConfig


def config():
    return RouterConfig(
        enabled=True,
        model=ModelConfig(provider="mock", name="primary"),
        fallback_models=(ModelConfig(provider="mock", name="secondary"),),
    )


@pytest.mark.parametrize(
    "output, count",
    [
        ([AgentResponse(content='{"route":"thinking_off"}')], 1),
        ([RuntimeError("private error"), AgentResponse(content='{"route":"thinking_off"}')], 2),
        ([AgentResponse(content="bad"), RuntimeError("private error")], 2),
    ],
)
async def test_fallback_attempts_share_context_and_record_safe_results(output, count):
    backend = Script(output)
    trace = await ReasoningRouter(backend).route(config(), [Message(role="user", content="Hello")])
    assert len(trace.attempts) == count
    assert "private error" not in trace.model_dump_json()
    assert len(backend.requests) == count
    if count == 2:
        assert backend.requests[0]["messages"] == backend.requests[1]["messages"]
        assert backend.requests[1]["config"].model.name == "secondary"
    if trace.status == "completed":
        assert trace.decision.requires_thinking is False
    else:
        assert trace.status == "fallback" and trace.decision is None


async def test_both_fail_executor_uses_on_and_override_skips_chain():
    agent, backend, _, executor = routed(response=RuntimeError("unavailable"))
    backend.responses = iter([RuntimeError("unavailable"), RuntimeError("unavailable")])
    options = agent.runtime.planning.model_copy(update={"router": config()})
    agent.runtime = agent.runtime.with_planning(options)
    result = await agent.run("Hello")
    assert result.planning.applied_thinking == "on"
    assert len(result.planning.router.attempts) == 2
    agent.runtime = agent.runtime.with_planning(
        options.model_copy(update={"reasoning_mode": "off"})
    )
    # Use another executor response without permitting another router request.
    executor.responses = iter([AgentResponse(content="Hello")])
    await agent.run("Hello again")
    assert len(backend.requests) == 2


async def test_cancellation_never_attempts_secondary():
    class Waiting(Script):
        async def run(self, **request):
            self.requests.append(request)
            raise asyncio.CancelledError

    backend = Waiting([])
    with pytest.raises(asyncio.CancelledError):
        await ReasoningRouter(backend).route(config(), [Message(role="user", content="Hello")])
    assert len(backend.requests) == 1

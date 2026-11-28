"""Stable default-runtime regressions, retained from the archived phase tests."""

import pytest

pytest.importorskip("langgraph")
from tests.test_runtime import Script, call
from yourmeow import AgentConfig, AgentResponse, Message, ModelConfig
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime.models import ExecutionContext


@pytest.mark.parametrize(
    "response,error",
    [
        (AgentResponse(content="", finish_reason="length"), "output_budget_exhausted"),
        (AgentResponse(content="  "), "empty_model_response"),
        (AgentResponse(content="partial", finish_reason="length"), "output_budget_exhausted"),
    ],
)
async def test_unusable_completion_is_failed_and_recorded(response, error):
    events = []

    async def observe(event):
        events.append(event)

    result = await LangGraphRuntime().run(
        config=AgentConfig(name="Generic", model=ModelConfig(provider="mock", name="fixture")),
        backend=Script([response]),
        messages=[Message(role="user", content="hello")],
        tools=[],
        context=ExecutionContext(run_id="test", observer=observe),
    )
    assert result.status == "failed" and result.error == error
    assert not any(e.type == "final_response" for e in events)
    assert any(e.type == "model_completed" and e.response == response for e in events)


async def test_truncated_tool_batch_is_not_executed():
    from tests.test_runtime import add

    result = await LangGraphRuntime().run(
        config=AgentConfig(name="Generic", model=ModelConfig(provider="mock", name="fixture")),
        backend=Script(
            [AgentResponse(content="", finish_reason="length", tool_calls=(call("partial"),))]
        ),
        messages=[Message(role="user", content="hello")],
        tools=[add],
    )
    assert result.status == "failed" and result.error == "output_budget_exhausted"
    assert result.tool_calls == 0

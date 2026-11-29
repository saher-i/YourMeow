"""Invalid argument requests are never repeated as executable work in a user turn."""

import json

import pytest

pytest.importorskip("langgraph")
from tests.test_runtime import Script, call, config
from yourmeow import AgentResponse, Message
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.tools import tool


@pytest.mark.parametrize("streaming", [False, True])
async def test_invalid_tool_removed_then_model_can_clarify_and_next_turn_resets(streaming):
    invoked = []

    @tool
    def record(value: int) -> int:
        """Record a known number."""
        invoked.append(value)
        return value

    class Backend(Script):
        async def run(self, **kwargs):
            self.available.append([t.name for t in kwargs["tools"]])
            return await super().run(**kwargs)

    backend = Backend(
        [
            AgentResponse(content="", tool_calls=(call(name="record", value="private-wrong"),)),
            AgentResponse(content="Which value?"),
            AgentResponse(content="", tool_calls=(call(name="record", value=3),)),
            AgentResponse(content="Recorded."),
        ]
    )
    backend.available = []
    runtime = LangGraphRuntime()
    params = {
        "config": config(),
        "backend": backend,
        "messages": [Message(role="user", content="go")],
        "tools": [record],
    }
    if streaming:
        result = [e async for e in runtime.stream(**params)][-1].result
    else:
        result = await runtime.run(**params)
    assert result.status == "completed" and not invoked
    assert backend.available == [["record"], []]
    failure = json.loads(backend.inputs[1][-1].content)
    assert failure["error"] == "invalid_arguments" and failure["retryable"] is False
    assert failure["error_details"]["issues"][0]["path"] == ["value"]
    assert "private-wrong" not in json.dumps(failure)
    assert (await runtime.run(**params)).status == "completed"
    assert invoked == [3]


async def test_stubborn_retry_terminates_without_another_model_loop():
    backend = Script(
        [
            AgentResponse(content="", tool_calls=(call(a="bad"),)),
            AgentResponse(content="", tool_calls=(call(a=4),)),
        ]
    )
    from tests.test_runtime import execute

    result = await execute(backend)
    assert result.status == "failed" and result.error == "tool_retry_blocked"
    assert result.model_calls == 2
    assert json.loads(result.messages[-1].content)["retryable"] is False


async def test_same_batch_invalid_then_valid_same_tool_is_blocked():
    backend = Script([AgentResponse(content="", tool_calls=(call(a="bad"), call("second", a=2)))])
    from tests.test_runtime import execute

    result = await execute(backend)
    assert result.status == "failed" and result.error == "tool_retry_blocked"
    assert [json.loads(m.content)["success"] for m in result.messages if m.role == "tool"] == [
        False,
        False,
    ]

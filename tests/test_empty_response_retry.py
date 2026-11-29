"""Bounded, visible retry of an empty completion that exhausted the configured budget."""

import pytest

from tests.test_planning import Script
from yourmeow import AgentConfig, AgentResponse, InferenceOptions, Message, ModelConfig, TokenUsage
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime.models import RuntimeConfig


def empty():
    return AgentResponse(content="", finish_reason="stop", usage=TokenUsage(completion_tokens=64))


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("thinking", ["on", "off"])
async def test_retry_keeps_exact_request_and_records_separate_invocations(streaming, thinking):
    backend = Script([empty(), AgentResponse(content="Usable answer")])
    runtime = LangGraphRuntime(RuntimeConfig(max_empty_response_retries=1))
    params = {
        "config": AgentConfig(
            name="Generic",
            model=ModelConfig(
                provider="mock",
                name="fixture",
                max_tokens=64,
                inference=InferenceOptions(thinking=thinking),
            ),
        ),
        "backend": backend,
        "tools": (),
        "messages": [Message(role="user", content="Hello")],
    }
    if streaming:
        events = [e async for e in runtime.stream(**params)]
        result = events[-1].result
        assert sum(e.type == "model_started" for e in events) == 2
        assert sum(e.type == "model_retry" for e in events) == 1
    else:
        result = await runtime.run(**params)
    assert result.status == "completed" and result.model_calls == 2 and result.tool_calls == 0
    assert backend.requests[0] == backend.requests[1]
    assert backend.requests[1]["config"].model.inference.thinking == thinking


@pytest.mark.parametrize(
    "retries,outputs,expected",
    [
        (0, [empty()], 1),
        (1, [empty(), empty()], 2),
        (1, [AgentResponse(content="", finish_reason="stop")], 1),
        (
            1,
            [
                AgentResponse(
                    content="",
                    raw_content="bad json",
                    structured_error="invalid_structured_action",
                    usage=TokenUsage(completion_tokens=64),
                )
            ],
            1,
        ),
    ],
)
async def test_no_unbounded_retry_or_retry_of_malformed_output(retries, outputs, expected):
    backend = Script(outputs)
    result = await LangGraphRuntime(RuntimeConfig(max_empty_response_retries=retries)).run(
        config=AgentConfig(
            name="Generic", model=ModelConfig(provider="mock", name="fixture", max_tokens=64)
        ),
        backend=backend,
        tools=(),
        messages=[Message(role="user", content="Hello")],
    )
    assert result.status == "failed" and result.model_calls == expected
    assert len(backend.requests) == expected


async def test_retry_after_tool_result_does_not_execute_tool_again():
    from yourmeow import ToolCallRequest
    from yourmeow.tools import tool

    executed = []

    @tool
    def operation() -> str:
        """Record a test operation."""
        executed.append(True)
        return "Done"

    backend = Script(
        [
            AgentResponse(
                content="", tool_calls=(ToolCallRequest(id="call", name="operation", arguments={}),)
            ),
            empty(),
            AgentResponse(content="Done"),
        ]
    )
    result = await LangGraphRuntime(RuntimeConfig(max_empty_response_retries=1)).run(
        config=AgentConfig(
            name="Generic", model=ModelConfig(provider="mock", name="fixture", max_tokens=64)
        ),
        backend=backend,
        tools=[operation],
        messages=[Message(role="user", content="Go")],
    )
    assert result.status == "completed" and result.model_calls == 3
    assert executed == [True] and result.tool_calls == 1
    assert backend.requests[1] == backend.requests[2]


async def test_retry_respects_model_call_limit():
    backend = Script([empty()])
    result = await LangGraphRuntime(
        RuntimeConfig(max_model_calls=1, max_empty_response_retries=1)
    ).run(
        config=AgentConfig(
            name="Generic", model=ModelConfig(provider="mock", name="fixture", max_tokens=64)
        ),
        backend=backend,
        tools=(),
        messages=[Message(role="user", content="Hello")],
    )
    assert result.status == "failed" and len(backend.requests) == 1

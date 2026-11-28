"""Model-only replay invariants; no server, runtime or executable tools."""

import asyncio
from copy import deepcopy

import pytest
from pydantic import ValidationError

from yourmeow import AgentConfig, AgentResponse, Message, MockBackend, ModelConfig, ToolCallRequest
from yourmeow.inference.replay import ReplayCase, replay_pairs, validate_cases
from yourmeow.preferences.generator import context_fingerprint


def fixture(identifier="selection"):
    model = ModelConfig(
        provider="mock", name="notebook", max_tokens=4096, temperature=0, request_timeout=180
    )
    messages = (
        Message(role="system", content="Generic notebook"),
        Message(role="user", content="Recorded context"),
    )
    return ReplayCase(
        id=identifier,
        source={"invocation_id": "historical"},
        source_model=model,
        messages=messages,
        tools=(),
        context_fingerprint=context_fingerprint(messages, ()),
        observed_input_tokens=100,
        expectations={"defined_before_generation": True},
    )


class Transport(MockBackend):
    def __init__(self, response=None):
        self.calls = []
        self.response = response or AgentResponse(
            content="",
            tool_calls=(
                ToolCallRequest(id="proposed", name="never_execute", arguments={"value": 1}),
            ),
        )

    async def run(self, **kwargs):
        self.calls.append(deepcopy(kwargs))
        return self.response


async def test_two_independent_requests_exact_context_and_only_thinking_differs():
    backend = Transport()
    cases = [fixture("a"), fixture("b")]
    before = [c.model_dump(mode="json") for c in cases]
    config = AgentConfig(name="Notebook", model=cases[0].source_model)
    results = await replay_pairs(backend, cases, config=config, context_window=8192)
    assert len(backend.calls) == 4 and len(results) == 4
    assert [r.thinking for r in results] == ["off", "on", "on", "off"]
    for first, second in [backend.calls[:2], backend.calls[2:]]:
        assert first["messages"] == second["messages"] and first["tools"] == second["tools"]
        assert first["config"].model.model_dump(exclude={"inference"}) == second[
            "config"
        ].model.model_dump(exclude={"inference"})
    assert all(len(c["messages"]) == 2 for c in backend.calls)  # No appended generated results.
    assert all(r.sample.response.tool_calls[0].name == "never_execute" for r in results)
    assert [c.model_dump(mode="json") for c in cases] == before
    assert config.model.inference is None


@pytest.mark.parametrize(
    "response,issue",
    [
        (AgentResponse(content="", finish_reason="length"), "output_budget_exhausted"),
        (AgentResponse(content=" "), "empty_model_response"),
    ],
)
async def test_unusable_outputs_are_preserved_without_retries(response, issue):
    backend = Transport(response)
    results = await replay_pairs(
        backend,
        [fixture()],
        config=AgentConfig(name="Notebook", model=fixture().source_model),
        context_window=8192,
    )
    assert len(backend.calls) == 2
    assert all(r.outcome == "unusable" and r.issue == issue for r in results)
    assert results[0].sample.response == response.model_copy(
        update={"inference_metrics": results[0].sample.response.inference_metrics}
    )
    assert all(r.observed_context_fits is None for r in results)


async def test_failed_transport_is_sanitized_and_not_retried():
    class Broken(Transport):
        async def run(self, **kwargs):
            self.calls.append(kwargs)
            raise TimeoutError("private credential text")

    backend = Broken()
    results = await replay_pairs(
        backend,
        [fixture()],
        config=AgentConfig(name="Notebook", model=fixture().source_model),
        context_window=8192,
    )
    assert len(backend.calls) == 2
    assert all(r.outcome == "failed" and r.issue == "TimeoutError" for r in results)
    assert "private credential" not in results[0].model_dump_json()


def test_admission_rejects_missing_context_mismatches_and_unknown_budget():
    case = fixture()
    config = AgentConfig(name="Notebook", model=case.source_model)
    with pytest.raises(ValueError, match="no truncation"):
        validate_cases([case], config=config, context_window=4200)
    with pytest.raises(ValueError, match="same provider/model"):
        validate_cases(
            [case],
            config=config.model_copy(
                update={"model": ModelConfig(provider="mock", name="other", max_tokens=4096)}
            ),
            context_window=8192,
        )
    with pytest.raises(ValidationError, match="fingerprint"):
        ReplayCase.model_validate({**case.model_dump(), "context_fingerprint": "changed"})
    with pytest.raises(ValidationError):
        ReplayCase.model_validate({**case.model_dump(), "observed_input_tokens": None})
    with pytest.raises(ValidationError):
        ReplayCase.model_validate(
            {**case.model_dump(), "tools": [lambda: pytest.fail("Never invoke a callable")]}
        )
    with pytest.raises(ValueError, match="local inference"):
        validate_cases(
            [case],
            config=config.model_copy(
                update={"model": ModelConfig(provider="openai", name="paid", max_tokens=4096)}
            ),
            context_window=8192,
        )


async def test_cancelled_stream_closes_and_starts_no_followup():
    class Waiting(Transport):
        closed = False

        async def stream(self, **kwargs):
            self.calls.append(kwargs)
            try:
                await asyncio.Event().wait()
                yield  # pragma: no cover
            finally:
                self.closed = True

    backend = Waiting()
    task = asyncio.create_task(
        replay_pairs(
            backend,
            [fixture()],
            config=AgentConfig(name="Notebook", model=fixture().source_model),
            context_window=8192,
        )
    )
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert backend.closed and len(backend.calls) == 1


async def test_callback_cannot_change_the_second_request_input():
    from yourmeow import ToolDefinition

    original = fixture()
    definition = ToolDefinition(
        name="inspect",
        description="Read only schema",
        input_schema={"type": "object", "properties": {"value": {"type": "number"}}},
    )
    case = ReplayCase.model_validate(
        {
            **original.model_dump(),
            "tools": [definition],
            "context_fingerprint": context_fingerprint(original.messages, (definition,)),
        }
    )
    backend = Transport()

    async def mutate(_):
        case.tools[0].input_schema["properties"]["value"]["type"] = "string"

    await replay_pairs(
        backend,
        [case],
        config=AgentConfig(name="Notebook", model=case.source_model),
        context_window=8192,
        on_result=mutate,
    )
    assert backend.calls[0]["tools"] == backend.calls[1]["tools"]
    assert backend.calls[1]["tools"][0].input_schema["properties"]["value"]["type"] == "number"
    with pytest.raises(ValueError, match="changed before execution"):
        validate_cases(
            [case],
            config=AgentConfig(name="Notebook", model=case.source_model),
            context_window=8192,
        )

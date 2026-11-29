"""One model completion selects an action; only fully validated actions reach the existing graph."""

import asyncio
import json
from types import SimpleNamespace
from typing import Literal
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("litellm")
from jsonschema import Draft202012Validator
from pydantic import BaseModel

from tests.test_llm import Stream, chunk, response
from yourmeow import AgentConfig, InferenceOptions, Message, ModelConfig, ToolDefinition
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.llm.errors import ConfigurationError
from yourmeow.llm.structured import ActionProtocol, canonical
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.tools import ToolRegistry, tool


@tool
def sample(
    text: str,
    count: int,
    amount: float | None,
    values: list[int],
    status: Literal["known", "unknown"],
    note: str = "",
) -> dict:
    """Use known typed values only; clarify missing information."""
    return {"count": count, "amount": amount, "values": values}


@tool
def total(amount: float) -> dict:
    """Return a known amount."""
    return {"amount": amount}


def cfg(thinking=None):
    return AgentConfig(
        name="Notebook",
        model=ModelConfig(
            provider="lmstudio",
            name="fixture",
            tool_calling="structured",
            inference=InferenceOptions(thinking=thinking),
        ),
    )


def backend(outputs):
    b = LiteLLMBackend(max_retries=0)
    b._llm = SimpleNamespace(acompletion=AsyncMock(side_effect=outputs))
    b._capabilities.validate = AsyncMock()
    return b


def action(name="sample", **overrides):
    values = {"text": "x", "count": 2, "amount": None, "values": [1, 2], "status": "unknown"}
    values.update(overrides)
    return {"action": "tool_calls", "calls": [{"tool_name": name, "arguments": values}]}


def test_bound_schema_and_deterministic_order_and_nullable_optional_fields():
    tools = ToolRegistry([sample, total]).definitions()
    a, b = ActionProtocol(tools), ActionProtocol(tuple(reversed(tools)))
    assert a.instruction == b.instruction and canonical(a.schema) == canonical(b.schema)
    assert a.fingerprint == b.fingerprint
    validator = Draft202012Validator(a.schema)
    assert validator.is_valid(action())
    # Wire grammar ensures an envelope; exact per-tool constraints run deterministically afterward.
    from yourmeow import AgentResponse

    assert "anyOf" not in a.schema and "$defs" not in a.schema
    for invalid in [
        action(amount="None"),
        action(count="2"),
        action(values=["1"]),
        action(status="invented"),
        action(name="total"),
    ]:
        assert validator.is_valid(invalid)
        rejected = a.decode(AgentResponse(content=json.dumps(invalid)))
        assert rejected.completion_issue == "invalid_structured_action"
        assert rejected.structured_error_details["code"] == "invalid_tool_arguments"
        assert not rejected.tool_calls
    assert validator.is_valid(
        {"action": "tool_calls", "calls": [{"tool_name": "total", "arguments": {"amount": 2.5}}]}
    )


def test_local_refs_remain_valid_for_exact_post_generation_validation():
    class Item(BaseModel):
        count: int

    schema = {
        "type": "object",
        "properties": {"item": {"$ref": "#/$defs/Item"}},
        "required": ["item"],
        "$defs": {"Item": Item.model_json_schema()},
    }
    p = ActionProtocol([ToolDefinition(name="nested", description="Nested", input_schema=schema)])
    assert Draft202012Validator(p.schema).is_valid(
        {
            "action": "tool_calls",
            "calls": [{"tool_name": "nested", "arguments": {"item": {"count": 1}}}],
        }
    )
    schema["properties"]["item"]["$ref"] = "https://example.invalid/schema"
    with pytest.raises(ValueError, match="local"):
        ActionProtocol([ToolDefinition(name="nested", description="Nested", input_schema=schema)])


@pytest.mark.parametrize("thinking", ["on", "off"])
@pytest.mark.parametrize("streaming", [False, True])
async def test_actual_graph_multiple_and_dependent_calls_and_normal_history(thinking, streaming):
    first = {
        "action": "tool_calls",
        "content": "I will calculate these amounts.",
        "calls": [
            {"tool_name": "total", "arguments": {"amount": 2}},
            {"tool_name": "total", "arguments": {"amount": 3}},
        ],
    }
    second = {"action": "tool_calls", "calls": [{"tool_name": "total", "arguments": {"amount": 5}}]}
    final = {"action": "respond", "content": "The result is 5."}
    outputs = [response(json.dumps(x)) for x in [first, second, final]]
    if streaming:
        outputs = [
            Stream(
                [chunk(text=json.dumps(x)[:8]), chunk(text=json.dumps(x)[8:]), chunk(finish="stop")]
            )
            for x in [first, second, final]
        ]
    b = backend(outputs)
    params = {
        "config": cfg(thinking),
        "backend": b,
        "messages": [
            Message(role="system", content="Static agent rules"),
            Message(role="user", content="Calculate"),
        ],
        "tools": [total],
    }
    runtime = LangGraphRuntime()
    if streaming:
        events = [e async for e in runtime.stream(**params)]
        result = events[-1].result
        assert not any(
            e.model_event and e.model_event.delta.startswith('{"action"') for e in events
        )
    else:
        result = await runtime.run(**params)
    assert result.status == "completed" and result.tool_calls == 3 and result.model_calls == 3
    assert result.response.content == "The result is 5."
    assert result.response.raw_content == json.dumps(final)
    requests = [c.kwargs for c in b._llm.acompletion.call_args_list]
    for request in requests:
        assert (
            "tools" not in request and request["response_format"]["json_schema"]["strict"] is True
        )
        assert request["extra_body"]["reasoning_effort"] == ("high" if thinking == "on" else "none")
    assert requests[0]["messages"][0]["content"] == requests[1]["messages"][0]["content"]
    assert any('"type":"tool_result"' in m["content"] for m in requests[1]["messages"])
    assert all(m["role"] != "tool" and "tool_calls" not in m for m in requests[1]["messages"])
    provisional = next(m for m in result.messages if m.tool_calls)
    assert provisional.content == first["content"]
    if streaming:
        finals = [e for e in events if e.type == "final_response"]
        assert len(finals) == 1 and finals[0].result.response.content == "The result is 5."
    calls = [c for m in result.messages for c in m.tool_calls]
    assert len({c.id for c in calls}) == 3
    assert [m.tool_call_id for m in result.messages if m.role == "tool"] == [c.id for c in calls]
    assert (
        result.messages[0].content == "Static agent rules"
    )  # protocol prefix is not accumulated in saved context


@pytest.mark.parametrize(
    "raw,finish,error",
    [
        ('{"action":"tool_calls","calls":[', "length", "output_budget_exhausted"),
        ('{"action":"respond","content":"done"}', "length", "output_budget_exhausted"),
        (json.dumps(action(amount="None")), "stop", "invalid_structured_action"),
        ('{"action":"respond","content":"a","content":"b"}', "stop", "invalid_structured_action"),
    ],
)
async def test_incomplete_and_invalid_outputs_never_execute(raw, finish, error):
    b = backend([response(raw, finish=finish)])
    result = await LangGraphRuntime().run(
        config=cfg(), backend=b, messages=[Message(role="user", content="go")], tools=[sample]
    )
    assert result.status == "failed" and result.error == error and result.tool_calls == 0


async def test_stream_cancellation_closes_provider_before_any_action():
    entered = asyncio.Event()

    class Waiting(Stream):
        async def __anext__(self):
            if not entered.is_set():
                entered.set()
                return chunk(text='{"action":"tool_calls",')
            await asyncio.Event().wait()

    stream = Waiting([])
    b = backend([stream])

    async def consume():
        return [
            e
            async for e in LangGraphRuntime().stream(
                config=cfg(),
                backend=b,
                messages=[Message(role="user", content="go")],
                tools=[total],
            )
        ]

    task = asyncio.create_task(consume())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert stream.closed


async def test_unsupported_provider_does_not_silently_use_native_tools():
    b = backend([])
    config = cfg().model_copy(
        update={"model": ModelConfig(provider="openai", name="x", tool_calling="structured")}
    )
    with pytest.raises(ConfigurationError):
        b.prepare_invocation(config=config, messages=[], tools=[])
    assert b._llm.acompletion.call_count == 0


@pytest.mark.parametrize("recording", ["full", "metadata", "off"])
async def test_recording_keeps_actual_wire_context_schema_only_when_permitted(recording, tmp_path):
    from yourmeow import YourMeow
    from yourmeow.sessions import RecordingPolicy, SessionService
    from yourmeow.sessions.sqlite import SQLiteRepository

    service = SessionService(SQLiteRepository(tmp_path / "structured.sqlite3"))
    handle = await service.create("notebook", "Notebook", policy=RecordingPolicy(mode=recording))
    b = backend([response('{"action":"respond","content":"private-fixture"}')])
    agent = YourMeow(config=cfg(), backend=b, runtime=LangGraphRuntime())
    result = await service.execution(handle, agent, "private-fixture").run()
    assert result.status == "completed"
    if recording == "off":
        assert not await service.repository.list("sessions")
    else:
        run = (await service.repository.list("runs", parent_id=handle.session.id))[0]
        inv = (await service.repository.list("model_invocations", parent_id=run.id))[0]
        assert (inv.response_schema is not None) == (recording == "full")
        assert inv.request_provenance.tool_calling_strategy == "structured"
        assert inv.request_provenance.native_tools_supplied is False
        if recording == "full":
            assert inv.messages[0].content.startswith("YourMeow structured actions")
            assert inv.response.raw_content == '{"action":"respond","content":"private-fixture"}'
        else:
            assert inv.messages is None and inv.response is None
    await service.aclose()


async def test_preference_candidate_reuses_exact_recorded_schema_without_protocol_duplication():
    from yourmeow.preferences.generator import CandidateGenerator, context_fingerprint
    from yourmeow.preferences.models import CandidateResponse, PreferenceExample
    from yourmeow.sessions import RecordingPolicy

    protocol = ActionProtocol([total.definition])
    messages = protocol.messages([Message(role="user", content="Use total 2")])
    tools = (total.definition,)
    example = PreferenceExample(
        dataset_id="dataset",
        agent_id="notebook",
        agent_name="Notebook",
        messages=messages,
        tools=tools,
        response_schema=protocol.schema,
        context_fingerprint=context_fingerprint(messages, tools, protocol.schema),
        source="custom",
        policy=RecordingPolicy(mode="full"),
    )
    candidate = CandidateResponse(
        example_id=example.id,
        requested_model=cfg().model,
        context_fingerprint=example.context_fingerprint,
    )
    b = backend(
        [
            response(
                '{"action":"tool_calls","calls":[{"tool_name":"total","arguments":{"amount":2}}]}'
            )
        ]
    )
    result = await CandidateGenerator().generate(example, candidate, b)
    assert result.status == "completed" and result.response.tool_calls[0].arguments == {"amount": 2}
    wire = b._llm.acompletion.call_args.kwargs
    assert len(wire["messages"]) == 2 and "tools" not in wire
    assert wire["response_format"]["json_schema"]["schema"] == protocol.schema


async def test_concurrent_profiled_requests_keep_separate_call_ids_and_results():
    from yourmeow.inference.profiler import ProfilingBackend

    b = backend([])

    async def generate(**params):
        name = "one" if any(m["content"] == "one" for m in params["messages"]) else "two"
        if '"type":"tool_result"' in params["messages"][-1]["content"]:
            return response(json.dumps({"action": "respond", "content": name + " done"}))
        return response(
            json.dumps(
                {
                    "action": "tool_calls",
                    "calls": [
                        {"tool_name": "total", "arguments": {"amount": 1 if name == "one" else 2}}
                    ],
                }
            )
        )

    b._llm.acompletion.side_effect = generate
    runtime = LangGraphRuntime()
    profiled = ProfilingBackend(b)
    results = await asyncio.gather(
        *(
            runtime.run(
                config=cfg(),
                backend=profiled,
                messages=[Message(role="user", content=name)],
                tools=[total],
            )
            for name in ["one", "two"]
        )
    )
    assert [r.response.content for r in results] == ["one done", "two done"]
    ids = [c.id for r in results for m in r.messages for c in m.tool_calls]
    assert len(set(ids)) == 2
    assert all(r.model_calls == 2 and r.tool_calls == 1 for r in results)


async def test_structured_stream_deadline_closes_partial_provider_stream():
    from yourmeow.runtime import RuntimeConfig

    class Waiting(Stream):
        async def __anext__(self):
            await asyncio.Event().wait()

    stream = Waiting([])
    b = backend([stream])
    runtime = LangGraphRuntime(RuntimeConfig(max_execution_seconds=0.02))
    events = [
        e
        async for e in runtime.stream(
            config=cfg(), backend=b, messages=[Message(role="user", content="go")], tools=[total]
        )
    ]
    assert events[-1].result.error == "execution_timeout" and stream.closed
    assert events[-1].result.tool_calls == 0


def test_schema_reference_checks_do_not_rewrite_literal_data_or_property_names():
    schema = {
        "type": "object",
        "properties": {
            "$ref": {"type": "string"},
            "payload": {
                "type": "object",
                "const": {"$ref": "literal-data"},
                "default": {"$id": "literal-data"},
            },
        },
        "required": ["$ref", "payload"],
        "additionalProperties": False,
    }
    protocol = ActionProtocol(
        [ToolDefinition(name="literal", description="Literal data", input_schema=schema)]
    )
    args = protocol.argument_schemas["literal"]
    assert args["properties"]["payload"]["const"] == {"$ref": "literal-data"}
    assert args["properties"]["payload"]["default"] == {"$id": "literal-data"}
    assert Draft202012Validator(protocol.schema).is_valid(
        {
            "action": "tool_calls",
            "calls": [
                {
                    "tool_name": "literal",
                    "arguments": {"$ref": "x", "payload": {"$ref": "literal-data"}},
                }
            ],
        }
    )


@pytest.mark.parametrize(
    "router_enabled,mode,expected",
    [(True, "adaptive", "high"), (False, "adaptive", "none"), (True, "off", "none")],
)
async def test_optional_planner_router_and_overrides_keep_structured_executor_request_scoped(
    router_enabled, mode, expected
):
    from tests.test_planning import Script, decision
    from yourmeow import AgentResponse
    from yourmeow.planning import PlanCat, PlanningConfig, ReasoningRouter, RouterConfig

    planner = Script([decision(thinking="off")])
    router = Script([AgentResponse(content='{"route":"thinking_on"}')])
    options = PlanningConfig(
        enabled=True,
        reasoning_mode=mode,
        model=ModelConfig(provider="mock", name="planner"),
        router=RouterConfig(
            enabled=router_enabled, model=ModelConfig(provider="mock", name="router")
        ),
    )
    runtime = LangGraphRuntime(
        planner=PlanCat(planner), router=ReasoningRouter(router), planning=options
    )
    b = backend([response('{"action":"respond","content":"done"}')])
    original = cfg("off")
    result = await runtime.run(
        config=original, backend=b, messages=[Message(role="user", content="hello")], tools=[total]
    )
    assert result.status == "completed" and len(planner.requests) == 1
    assert len(router.requests) == int(router_enabled and mode == "adaptive")
    request = b._llm.acompletion.call_args.kwargs
    assert request["extra_body"]["reasoning_effort"] == expected and "tools" not in request
    assert (
        original.model.inference.thinking == "off" and original.model.tool_calling == "structured"
    )
    assert not any("PlanCat advisory" in m.content for m in result.messages)


def test_cache_probe_requires_unambiguous_log_evidence_and_never_returns_transcripts(tmp_path):
    from examples.probe_prompt_cache import log_evidence

    path = tmp_path / "server.log"
    body = "Received request: POST to /v1/chat/completions\nprivate transcript\nPrompt cache restore: cached_tokens=256 uncached_tokens=17 lifetime_efficiency=1%\n"
    path.write_text(body)
    evidence = log_evidence(path, 0)
    assert evidence["cached_tokens"] == 256 and evidence["uncached_tokens"] == 17
    assert "private transcript" not in json.dumps(evidence)
    path.write_text(body + "Received request: POST to /v1/chat/completions\n")
    assert log_evidence(path, 0)["cached_tokens"] is None


@pytest.mark.parametrize("finish", ["unknown", "content_filter", "tool_calls"])
async def test_unconfirmed_or_filtered_completion_never_executes_even_parseable_json(finish):
    b = backend(
        [
            response(
                '{"action":"tool_calls","calls":[{"tool_name":"total","arguments":{"amount":2}}]}',
                finish=finish,
            )
        ]
    )
    result = await LangGraphRuntime().run(
        config=cfg(), backend=b, messages=[Message(role="user", content="go")], tools=[total]
    )
    assert result.status == "failed" and result.tool_calls == 0
    assert result.response.finish_reason == finish


def test_simple_envelope_rejects_entire_batch_before_normalizing_any_valid_call(monkeypatch):
    import yourmeow.llm.structured as module
    from yourmeow import AgentResponse

    created = []
    monkeypatch.setattr(module, "uuid4", lambda: created.append(True))
    p = ActionProtocol([total.definition])
    raw = {
        "action": "tool_calls",
        "calls": [
            {"tool_name": "total", "arguments": {"amount": 2}},
            {"tool_name": "total", "arguments": {"amount": None}},
        ],
    }
    assert Draft202012Validator(p.schema).is_valid(raw)
    result = p.decode(AgentResponse(content=json.dumps(raw)))
    assert result.tool_calls == () and created == []
    assert result.structured_error_details == {
        "code": "invalid_tool_arguments",
        "call_index": 1,
        "tool_name": "total",
        "violations": [{"path": ["amount"], "rule": "type"}],
    }
    assert "null" not in json.dumps(result.structured_error_details)


@pytest.mark.parametrize(
    "raw",
    [
        '{"action":"tool_calls","calls":[{"tool_name":"total","arguments":{"amount":1e999}}]}',
        '{"action":"respond","content":"x","calls":[{"tool_name":"total","arguments":{"amount":1}}]}',
        '{"action":"tool_calls","calls":[]}',
        '{"action":"respond"}',
    ],
)
def test_simple_envelope_rejects_invalid_actions_without_repair(raw):
    from yourmeow import AgentResponse

    rejected = ActionProtocol([total.definition]).decode(AgentResponse(content=raw))
    assert rejected.completion_issue == "invalid_structured_action" and not rejected.tool_calls
    assert rejected.raw_content == raw


def test_mlxserve_resolution_has_independent_explicit_thinking_and_no_cloud_key(monkeypatch):
    from yourmeow.llm.providers import resolve
    from yourmeow.preferences.generator import requires_remote_acknowledgement

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for mode in ["on", "off"]:
        model = ModelConfig(
            provider="mlxserve", name="org/model", inference=InferenceOptions(thinking=mode)
        )
        request = resolve(model)
        assert request["model"] == "openai/org/model" and request["custom_llm_provider"] == "openai"
        assert request["api_base"] == "http://127.0.0.1:11234/v1"
        assert request["extra_body"] == {"enable_thinking": mode == "on"}
        assert request["num_retries"] == 0
        assert LiteLLMBackend.supports_structured_output(model)
        assert not requires_remote_acknowledgement(model)


async def test_mlxserve_capability_discovery_checks_identifier_without_inference(monkeypatch):
    import httpx

    from yourmeow.inference.capabilities import CapabilityResolver
    from yourmeow.llm.errors import CapabilityError

    original = httpx.AsyncClient
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"data": [{"id": "org/model", "meta": {"engine": "mlx"}}]})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    resolver = CapabilityResolver()
    assert (
        await resolver.resolve(ModelConfig(provider="mlxserve", name="org/model"))
    ).thinking_modes == ("off", "on")
    with pytest.raises(CapabilityError):
        await resolver.resolve(ModelConfig(provider="mlxserve", name="missing"))
    assert all(r.method == "GET" and r.url.path == "/v1/models" for r in calls)


def test_legacy_recorded_union_schema_can_still_validate_without_rewriting_context():
    from yourmeow import AgentResponse

    p = ActionProtocol([total.definition])
    p.schema = {
        "anyOf": [
            {
                "type": "object",
                "properties": {
                    "action": {"const": "tool_calls"},
                    "calls": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "tool_name": {"const": "total"},
                                "arguments": total.definition.input_schema,
                            },
                            "required": ["tool_name", "arguments"],
                        },
                    },
                },
                "required": ["action", "calls"],
            }
        ]
    }
    saved = json.loads(json.dumps(p.schema))
    result = p.decode(
        AgentResponse(
            content='{"action":"tool_calls","calls":[{"tool_name":"total","arguments":{"amount":2}}]}'
        )
    )
    assert result.tool_calls[0].arguments == {"amount": 2}
    assert p.schema == saved


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('{"action":"respond","content":"Hel', "Hel"),
        ('{"action":"respond","content":"hello\\nwor', "hello\nwor"),
        ('{"action":"respond","content":"quote \\"ok', 'quote "ok'),
        ('{"action":"respond","content":"cat \\uD83D', "cat "),
        ('{"action":"respond","content":"cat \\uD83D\\uDE3A', "cat 😺"),
        ('{"content":"Hello","action":"respond"}', "Hello"),
        ('{"action":"tool_calls","calls":[{"content":"not speech"', ""),
        ('{"content":"not yet classified', ""),
        ('{"reasoning_content":"private', ""),
    ],
)
def test_structured_response_preview_only_decodes_known_response_content(raw, expected):
    assert ActionProtocol.response_prefix(raw) == expected


async def test_structured_response_streams_before_completion_without_duplicate_final_text():
    released = asyncio.Event()

    class Paused(Stream):
        def __init__(self):
            super().__init__([])
            self.index = 0

        async def __anext__(self):
            self.index += 1
            if self.index == 1:
                return chunk(text='{"action":"respond","content":"Hel')
            if self.index == 2:
                await released.wait()
                return chunk(text='lo"}')
            if self.index == 3:
                return chunk(finish="stop")
            raise StopAsyncIteration

    provider = Paused()
    b = backend([provider])
    stream = b.stream(config=cfg(), messages=[Message(role="user", content="hi")], tools=[])
    first = await anext(stream)
    assert first.type == "text_delta" and first.delta == "Hel" and provider.index == 1
    released.set()
    remaining = [event async for event in stream]
    assert first.delta + "".join(e.delta for e in remaining if e.type == "text_delta") == "Hello"
    assert remaining[-1].response.content == "Hello"
    assert provider.closed


async def test_draft_followed_by_invalid_action_never_becomes_executable_or_final():
    b = backend(
        [
            Stream(
                [
                    chunk(text='{"action":"respond","content":"Draft'),
                    chunk(text='","calls":[{"tool_name":"total","arguments":{"amount":2}}]}'),
                    chunk(finish="stop"),
                ]
            )
        ]
    )
    events = [
        e
        async for e in LangGraphRuntime().stream(
            config=cfg(), backend=b, messages=[Message(role="user", content="go")], tools=[total]
        )
    ]
    assert any(e.model_event and e.model_event.delta == "Draft" for e in events)
    assert not any(e.type in {"tool_started", "final_response"} for e in events)
    assert events[-1].result.status == "failed"


async def test_structured_draft_never_includes_provider_reasoning_content():
    reason = chunk()
    reason["choices"][0]["delta"]["reasoning_content"] = "private provider reasoning"
    b = backend(
        [
            Stream(
                [
                    reason,
                    chunk(text='{"action":"respond","content":"Visible"}'),
                    chunk(finish="stop"),
                ]
            )
        ]
    )
    events = [
        e
        async for e in b.stream(
            config=cfg(), messages=[Message(role="user", content="hi")], tools=[]
        )
    ]
    assert "".join(e.delta for e in events if e.type == "text_delta") == "Visible"
    assert "private provider reasoning" not in json.dumps(
        [e.model_dump(mode="json") for e in events]
    )


async def test_closing_stream_after_first_draft_closes_provider_without_execution():
    provider = Stream([chunk(text='{"action":"respond","content":"Draft')])
    b = backend([provider])
    stream = b.stream(config=cfg(), messages=[Message(role="user", content="hi")], tools=[])
    first = await anext(stream)
    assert first.delta == "Draft"
    await stream.aclose()
    assert provider.closed


@pytest.mark.parametrize("invalid", [False, True])
def test_tool_action_with_text_still_validates_every_argument(invalid):
    from yourmeow import AgentResponse

    protocol = ActionProtocol(ToolRegistry([total]).definitions())
    payload = {
        "action": "tool_calls",
        "content": "I will check both amounts.",
        "calls": [
            {"tool_name": "total", "arguments": {"amount": 2}},
            {"tool_name": "total", "arguments": {"amount": "None" if invalid else 3}},
        ],
    }
    decoded = protocol.decode(AgentResponse(content=json.dumps(payload)))
    if invalid:
        assert decoded.structured_error_details["code"] == "invalid_tool_arguments"
        assert decoded.structured_error_details["call_index"] == 1
        assert not decoded.tool_calls and not decoded.content
    else:
        assert decoded.content == payload["content"]
        assert len(decoded.tool_calls) == 2 and not decoded.structured_error


def test_new_tool_results_are_objects_but_recorded_wire_inputs_are_unchanged():
    from yourmeow import ToolCallRequest

    protocol = ActionProtocol(ToolRegistry([total]).definitions())
    messages = [
        Message(
            role="assistant",
            content="",
            tool_calls=(ToolCallRequest(id="c", name="total", arguments={"amount": 2}),),
        ),
        Message(role="tool", tool_call_id="c", content='{"success":true,"output":{"amount":2}}'),
    ]
    wire = protocol.messages(messages)
    assert json.loads(wire[-1].content)["result"] == {"success": True, "output": {"amount": 2}}
    legacy = Message(role="user", content='{"type":"tool_result","result":"{\\"success\\":true}"}')
    assert protocol.messages([legacy])[-1] == legacy

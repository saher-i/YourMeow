"""Named-route inference through the same router/runtime; no model server required."""

import json

import pytest

pytest.importorskip("langgraph")
from tests.test_planning import Script, decision
from tests.test_reasoning_router import routed
from yourmeow import AgentResponse, Message
from yourmeow.planning import ReasoningRouter


def configure(agent):
    cfg = agent.runtime.planning
    agent.runtime = agent.runtime.with_planning(
        cfg.model_copy(
            update={"router": cfg.router.model_copy(update={"route_format": "named_routes"})}
        )
    )
    return agent


@pytest.mark.parametrize("route,thinking", [("thinking_off", "off"), ("thinking_on", "on")])
@pytest.mark.parametrize("streaming", [False, True])
async def test_named_routes_normalize_once_and_preserve_context(route, thinking, streaming):
    agent, router, planner, executor = routed(
        response=AgentResponse(content=json.dumps({"route": route}))
    )
    configure(agent)
    history = [
        Message(role="user", content="established context"),
        Message(role="assistant", content="previous reply"),
    ]
    if streaming:
        result = [e async for e in agent.stream("latest correction", history=history)][-1].result
    else:
        result = await agent.run("latest correction", history=history)
    assert (
        result.planning.applied_thinking == thinking
        and result.planning.router.selected_route == route
    )
    assert len(router.requests) == 1 and not planner.requests
    request = router.requests[0]
    assert (
        request["tools"] == ()
        and len(request["messages"]) == 1
        and request["messages"][0].role == "user"
    )
    text = request["messages"][0].content
    assert "<routes>" in text and text.index("established context") < text.index(
        "previous reply"
    ) < text.index("latest correction")
    assert "available_tools" not in text
    assert executor.requests[0]["config"].model.inference.thinking == thinking


@pytest.mark.parametrize(
    "response,reason",
    [
        (AgentResponse(content='{"route":"other"}'), "unmatched_route"),
        (AgentResponse(content='{"route":"unknown"}'), "invalid_router_output"),
        (AgentResponse(content='{"requires_thinking":false}'), "invalid_router_output"),
        (
            AgentResponse(content='{"route":"thinking_off","explanation":"extra"}'),
            "invalid_router_output",
        ),
        (AgentResponse(content="", finish_reason="length"), "output_budget_exhausted"),
    ],
)
async def test_named_invalid_or_unmatched_is_conservative_no_retry(response, reason):
    agent, router, _, _ = routed(response=response)
    configure(agent)
    result = await agent.run("request")
    assert (
        result.planning.applied_thinking == "on"
        and result.planning.router.fallback_reason == reason
    )
    assert len(router.requests) == 1


async def test_named_native_schema_exposes_exact_route_contract():
    agent, _, _, _ = routed()
    configure(agent)
    backend = Script([])
    requests = []
    backend.supports_structured_output = lambda model: True

    async def native(**request):
        requests.append(request)
        schema = request["schema"]
        assert set(schema["properties"]) == {"route"} and schema["additionalProperties"] is False
        assert set(schema["properties"]["route"]["enum"]) == {
            "thinking_on",
            "thinking_off",
            "other",
        }
        return AgentResponse(content='{"route":"thinking_off"}')

    backend.run_structured = native
    agent.runtime.router = ReasoningRouter(backend)
    result = await agent.run("hello")
    assert len(requests) == 1 and result.planning.router.output_format == "json_schema"


@pytest.mark.parametrize("mode", ["on", "off"])
async def test_named_explicit_overrides_skip_router_and_keep_optional_planner(mode):
    agent, router, planner, _ = routed(
        mode=mode, planner_enabled=True, plans=[decision("off" if mode == "on" else "on")]
    )
    configure(agent)
    result = await agent.run("request")
    assert not router.requests and len(planner.requests) == 1
    assert result.planning.applied_thinking == mode
    assert result.planning.router.route_format == "named_routes"


@pytest.mark.parametrize("mode", ["off", "metadata", "full"])
async def test_named_private_inputs_and_history_survive_only_per_policy(mode, tmp_path):
    pytest.importorskip("aiosqlite")
    from yourmeow.sessions import RecordingPolicy, SessionService
    from yourmeow.sessions.export import export_session
    from yourmeow.sessions.sqlite import SQLiteRepository

    agent, _, _, _ = routed(response=AgentResponse(content='{"route":"thinking_off"}'))
    configure(agent)
    service = SessionService(SQLiteRepository(tmp_path / "data.sqlite3"))
    handle = await service.create(
        "notebook",
        "Generic Notebook",
        policy=RecordingPolicy(mode=mode, patterns=("private-target",)),
    )
    try:
        result = await service.execution(handle, agent, "private-target").run()
        assert "private-target" in result.planning.router.input_text
        if mode == "off":
            assert await service.repository.list("runs") == []
        else:
            exported = await export_session(service.repository, handle.session.id)
            router = exported["runs"][0]["run"]["planning"]["router"]
            assert router["selected_route"] == "thinking_off"
            assert ("input_text" in router) == (mode == "full")
            assert "private-target" not in json.dumps(exported)
    finally:
        await service.aclose()


def test_legacy_classifier_metadata_is_readable_but_not_emitted_for_new_routes():
    from yourmeow.planning import RoutingTrace

    legacy = RoutingTrace(
        status="completed",
        provider="transformers",
        model="historical",
        implementation="classifier",
        predicted_label="no_think",
        thinking_probability=0.2,
    )
    assert legacy.model_dump()["predicted_label"] == "no_think"
    current = RoutingTrace(
        status="completed", provider="lmstudio", model="router", selected_route="thinking_off"
    )
    assert "classifier_config_snapshot" not in current.model_dump()
    assert current.model_dump()["selected_route"] == "thinking_off"


def test_retired_boolean_format_cannot_be_enabled():
    from pydantic import ValidationError

    from yourmeow import ModelConfig
    from yourmeow.planning import RouterConfig

    model = ModelConfig(provider="mock", name="any-named-router")
    assert RouterConfig(model=model).route_format == "named_routes"
    with pytest.raises(ValidationError):
        RouterConfig(model=model, route_format="boolean")


def test_historical_boolean_trace_metadata_remains_readable():
    from yourmeow.planning import RoutingTrace

    historical = RoutingTrace(
        status="completed", provider="lmstudio", model="historical-router", route_format="boolean"
    )
    assert historical.route_format == "boolean"

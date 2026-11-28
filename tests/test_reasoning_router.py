"""Reasoning-only routing through the real graph; scripted backends and no servers."""

import asyncio
import json

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("jsonschema")
from tests.test_planning import Blocking, Script, decision, setup
from yourmeow import AgentResponse, InferenceOptions, Message, ModelConfig, ToolCallRequest
from yourmeow.planning import PlanningConfig, ReasoningRouter, RouterConfig
from yourmeow.runtime.models import RuntimeConfig
from yourmeow.tools import tool


def routed(
    requires=True,
    *,
    mode="adaptive",
    planner_enabled=False,
    router_enabled=True,
    response=None,
    plans=None,
    responses=None,
):
    agent, planner, executor = setup(plans=plans, responses=responses)
    router = Script(
        [
            response
            or AgentResponse(
                content=json.dumps({"route": "thinking_on" if requires else "thinking_off"})
            )
        ]
    )
    agent.runtime.router = ReasoningRouter(router)
    options = PlanningConfig(
        enabled=planner_enabled,
        reasoning_mode=mode,
        model=agent.runtime.planning.model,
        router=RouterConfig(
            enabled=router_enabled, model=ModelConfig(provider="mock", name="router")
        ),
    )
    agent.runtime = agent.runtime.with_planning(options)
    return agent, router, planner, executor


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("requires", [False, True])
async def test_router_alone_controls_thinking_not_planning(streaming, requires):
    agent, router, planner, executor = routed(requires)
    if streaming:
        events = [
            e
            async for e in agent.stream(
                "latest", history=[Message(role="user", content="Earlier context")]
            )
        ]
        result = events[-1].result
        assert [e.type for e in events].count("router_started") == 1
        assert [e.type for e in events].count("router_completed") == 1
        assert not any(e.type == "planner_started" for e in events)
    else:
        result = await agent.run(
            "latest", history=[Message(role="user", content="Earlier context")]
        )
    assert len(router.requests) == len(executor.requests) == 1 and not planner.requests
    assert result.planning.status == "disabled" and not result.planning.planner_invoked
    assert result.planning.router.decision.requires_thinking is requires
    assert result.planning.applied_thinking == ("on" if requires else "off")
    request = router.requests[0]
    assert request["tools"] == ()
    payload = json.loads(
        request["messages"][-1]
        .content.split("<conversation>\n", 1)[1]
        .split("\n</conversation>", 1)[0]
    )
    assert [m["role"] for m in payload] == ["user", "user"]
    assert payload[-1]["content"] == "latest"
    assert "available_tools" not in payload


@pytest.mark.parametrize("mode", ["on", "off"])
@pytest.mark.parametrize("planner_enabled", [False, True])
async def test_explicit_override_skips_router_without_suppressing_optional_planner(
    mode, planner_enabled
):
    agent, router, planner, executor = routed(
        mode=mode,
        planner_enabled=planner_enabled,
        plans=[decision("off" if mode == "on" else "on")],
    )
    result = await agent.run("hello")
    assert not router.requests and len(planner.requests) == int(planner_enabled)
    assert result.planning.router.status == "skipped"
    assert result.planning.router.skip_reason == "explicit_override"
    assert (
        result.planning.applied_thinking
        == executor.requests[0]["config"].model.inference.thinking
        == mode
    )


@pytest.mark.parametrize("requires", [False, True])
async def test_optional_planner_is_always_once_and_advisory_router_still_controls_thinking(
    requires,
):
    agent, router, planner, executor = routed(
        requires, planner_enabled=True, plans=[decision("off" if requires else "on", complex=True)]
    )
    result = await agent.run("request")
    assert len(router.requests) == len(planner.requests) == 1
    assert result.planning.planner_invoked
    assert result.planning.applied_thinking == ("on" if requires else "off")
    assert any("PlanCat advisory" in m.content for m in executor.requests[0]["messages"])
    assert not any("PlanCat advisory" in m.content for m in result.messages)


@pytest.mark.parametrize(
    "response,reason",
    [
        (AgentResponse(content="not JSON"), "invalid_router_output"),
        (AgentResponse(content='{"requires_thinking":"false"}'), "invalid_router_output"),
        (AgentResponse(content='{"requires_planning":false}'), "invalid_router_output"),
        (
            AgentResponse(content='{"requires_thinking":false,"checklist":[]}'),
            "invalid_router_output",
        ),
        (AgentResponse(content="", finish_reason="length"), "output_budget_exhausted"),
        (RuntimeError("private provider details"), "RuntimeError"),
        (
            AgentResponse(
                content="", tool_calls=(ToolCallRequest(id="bad", name="unexecuted", arguments={}),)
            ),
            "router_requested_tools",
        ),
    ],
)
async def test_router_failure_on_no_automatic_planner_and_no_retry(response, reason):
    agent, router, planner, executor = routed(response=response)
    result = await agent.run("request")
    assert len(router.requests) == len(executor.requests) == 1 and not planner.requests
    assert result.planning.router.fallback_reason == reason
    assert result.planning.applied_thinking == "on"
    assert "private provider details" not in result.model_dump_json()


async def test_planner_failure_overrides_valid_false_router_with_conservative_on():
    agent, router, planner, _ = routed(
        False, planner_enabled=True, plans=[AgentResponse(content="invalid")]
    )
    result = await agent.run("request")
    assert len(router.requests) == len(planner.requests) == 1
    assert result.planning.router.decision.requires_thinking is False
    assert result.planning.applied_thinking == "on" and result.planning.status == "fallback"


async def test_router_failure_stays_on_even_if_optional_planner_recommends_off():
    agent, _, planner, _ = routed(
        response=AgentResponse(content="invalid"), planner_enabled=True, plans=[decision("off")]
    )
    result = await agent.run("request")
    assert len(planner.requests) == 1 and result.planning.applied_thinking == "on"


async def test_router_timeout_falls_back_on():
    agent, _, planner, executor = routed()
    agent.runtime.router = ReasoningRouter(Blocking())
    cfg = agent.runtime.planning.router.model_copy(update={"timeout_seconds": 0.01})
    agent.runtime = agent.runtime.with_planning(
        agent.runtime.planning.model_copy(update={"router": cfg})
    )
    result = await agent.run("request")
    assert result.planning.router.fallback_reason == "router_timeout"
    assert (
        result.planning.applied_thinking == "on"
        and not planner.requests
        and len(executor.requests) == 1
    )


@pytest.mark.parametrize("streaming", [False, True])
async def test_router_cancellation_stops_everything(streaming):
    agent, _, planner, executor = routed(planner_enabled=True)
    blocking = Blocking()
    agent.runtime.router = ReasoningRouter(blocking)

    async def run():
        if streaming:
            async for _ in agent.stream("request"):
                pass
        else:
            await agent.run("request")

    task = asyncio.create_task(run())
    await blocking.entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not planner.requests and not executor.requests and blocking.cancelled


async def test_optional_planner_cancellation_stops_executor():
    agent, router, _, executor = routed(planner_enabled=True)
    blocking = Blocking()
    agent.runtime.planner.backend = blocking
    task = asyncio.create_task(agent.run("request"))
    await blocking.entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(router.requests) == 1 and not executor.requests


async def test_router_is_within_overall_deadline():
    agent, _, planner, executor = routed()
    agent.runtime.router = ReasoningRouter(Blocking())
    agent.runtime.config = RuntimeConfig(max_execution_seconds=0.01)
    result = await agent.run("request")
    assert result.status == "limit_exceeded" and result.error == "execution_timeout"
    assert (
        result.planning.router.status == "cancelled"
        and not planner.requests
        and not executor.requests
    )


async def test_router_disabled_preserves_existing_plancat_adaptive_path():
    agent, router, planner, _ = routed(
        router_enabled=False, planner_enabled=True, plans=[decision("off")]
    )
    result = await agent.run("request")
    assert (
        not router.requests
        and len(planner.requests) == 1
        and result.planning.applied_thinking == "off"
    )


@pytest.mark.parametrize("thinking", ["on", "off", None])
async def test_both_disabled_preserve_existing_executor_configuration(thinking):
    agent, router, planner, executor = routed(mode="configured", router_enabled=False)
    configured = InferenceOptions(thinking=thinking) if thinking else None
    agent.config = agent.config.model_copy(
        update={"model": agent.config.model.model_copy(update={"inference": configured})}
    )
    result = await agent.run("request")
    assert not router.requests and not planner.requests
    assert executor.requests[0]["config"].model.inference == configured
    assert result.planning.applied_thinking == thinking


@pytest.mark.parametrize("planner_enabled", [False, True])
async def test_tools_work_without_or_with_optional_planner_and_mode_is_fixed_across_loop(
    planner_enabled,
):
    effects = []

    @tool
    def multiply(a: float) -> dict:
        """Double a number."""
        effects.append(a)
        return {"result": a * 2}

    agent, router, planner, executor = routed(
        False,
        planner_enabled=planner_enabled,
        responses=[
            AgentResponse(
                content="",
                tool_calls=(ToolCallRequest(id="same", name="multiply", arguments={"a": 3}),),
            ),
            AgentResponse(content="6"),
        ],
    )
    agent.get_tools = lambda: (multiply,)
    result = await agent.run("double 3")
    assert effects == [3] and result.model_calls == 2 and result.tool_calls == 1
    assert len(router.requests) == 1 and len(planner.requests) == int(planner_enabled)
    assert all(r["config"].model.inference.thinking == "off" for r in executor.requests)


async def test_concurrent_requests_have_independent_decisions():
    agent, _, planner, _ = routed(
        responses=[AgentResponse(content="one"), AgentResponse(content="two")]
    )

    class Router(Script):
        async def run(self, **request):
            self.requests.append(request)
            text = json.loads(
                request["messages"][-1]
                .content.split("<conversation>\n", 1)[1]
                .split("\n</conversation>", 1)[0]
            )[-1]["content"]
            await asyncio.sleep(0.01)
            return AgentResponse(
                content=json.dumps(
                    {"route": "thinking_on" if text == "complex" else "thinking_off"}
                )
            )

    router = Router([])
    agent.runtime.router = ReasoningRouter(router)
    a, b = await asyncio.gather(agent.run("complex"), agent.run("simple"))
    assert a.planning.applied_thinking == "on" and b.planning.applied_thinking == "off"
    assert len(router.requests) == 2 and not planner.requests and a.run_id != b.run_id
    assert agent.config.model.inference.thinking == "off"


@pytest.mark.parametrize("mode", ["off", "metadata", "full"])
async def test_router_recording_modes_and_restoration(mode, tmp_path):
    pytest.importorskip("aiosqlite")
    from yourmeow.sessions import RecordingPolicy, SessionService
    from yourmeow.sessions.export import export_session
    from yourmeow.sessions.sqlite import SQLiteRepository

    agent, router, planner, _ = routed(False)
    service = SessionService(SQLiteRepository(tmp_path / "sessions.sqlite3"))
    handle = await service.create("notebook", "Generic notebook", policy=RecordingPolicy(mode=mode))
    result = await service.execution(handle, agent, "hello").run()
    if mode == "off":
        assert await service.repository.list("runs") == []
    else:
        saved = await export_session(service.repository, handle.session.id)
        trace = saved["runs"][0]["run"]["planning"]
        assert (
            trace["status"] == "disabled"
            and trace["router"]["decision"]["requires_thinking"] is False
        )
        assert ("output_text" in trace["router"]) == (mode == "full")
        await service.aclose()
        service = SessionService(SQLiteRepository(tmp_path / "sessions.sqlite3"))
        if mode == "full":
            restored = await service.attach(handle.session.id)
            assert restored.history == list(result.messages[1:])
            assert len(router.requests) == 1 and not planner.requests
    await service.aclose()


async def test_recovery_marks_running_router_interrupted_even_with_plancat_disabled(tmp_path):
    pytest.importorskip("aiosqlite")
    from yourmeow.sessions import SessionService
    from yourmeow.sessions.models import Run, Session, Turn
    from yourmeow.sessions.sqlite import SQLiteRepository

    repository = SQLiteRepository(tmp_path / "recovery.sqlite3")
    session = Session(agent_id="notebook", agent_name="Notebook", recording_mode="full")
    turn = Turn(session_id=session.id, run_id="pending", user_message="hello", sequence=1)
    run = Run(
        session_id=session.id,
        turn_id=turn.id,
        agent_id="notebook",
        agent_version="test",
        prompt_fingerprint="test",
        planning={"status": "disabled", "planner_invoked": False, "router": {"status": "running"}},
    )
    turn.run_id = run.id
    await repository.save(session, turn, run)
    await repository.aclose()
    service = SessionService(SQLiteRepository(tmp_path / "recovery.sqlite3"))
    await service.start()
    saved = await service.repository.get("runs", run.id)
    assert saved.status == "interrupted" and saved.planning["status"] == "disabled"
    assert saved.planning["router"]["status"] == "interrupted"
    await service.aclose()


async def test_native_schema_is_binary_and_failed_request_keeps_requested_format():
    agent, _, _, _ = routed()
    router = Script([])
    router.supports_structured_output = lambda model: True
    requests = []

    async def structured(**request):
        requests.append(request)
        assert set(request["schema"]["properties"]) == {"route"}
        assert request["schema"]["additionalProperties"] is False
        assert "tools" not in request
        raise TimeoutError()

    router.run_structured = structured
    agent.runtime.router = ReasoningRouter(router)
    result = await agent.run("request")
    assert len(requests) == 1 and result.planning.router.output_format == "json_schema"
    assert (
        result.planning.router.fallback_reason == "router_timeout"
        and result.planning.applied_thinking == "on"
    )


async def test_existing_profiler_preserves_native_router_schema_boundary():
    from yourmeow.inference import ProfilingBackend

    agent, _, planner, _ = routed()
    inner = Script([])
    inner.supports_structured_output = lambda model: True
    requests = []

    async def structured(**request):
        requests.append(request)
        return AgentResponse(content='{"route":"thinking_off"}')

    inner.run_structured = structured
    agent.runtime.router = ReasoningRouter(ProfilingBackend(inner))
    result = await agent.run("request")
    assert len(requests) == 1 and not planner.requests
    assert result.planning.router.output_format == "json_schema"
    assert result.planning.router.inference_metrics.values["end_to_end_seconds"].value >= 0
    assert result.planning.applied_thinking == "off"

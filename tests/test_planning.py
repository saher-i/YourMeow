"""PlanCat boundary tests: scripted responses, no model server or domain side effects."""

import asyncio
import json
from contextlib import aclosing

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("jsonschema")
from yourmeow import (
    AgentConfig,
    AgentResponse,
    InferenceOptions,
    Message,
    MockBackend,
    ModelConfig,
    ToolCallRequest,
    YourMeow,
)
from yourmeow.planning import PlanCat, PlanningConfig
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime.models import RuntimeConfig
from yourmeow.tools import tool


def decision(thinking="off", complex=False):
    return AgentResponse(
        content=json.dumps(
            {
                "complexity": "complex" if complex else "simple",
                "thinking": thinking,
                "justification": "Coordinate established constraints."
                if complex
                else "Simple request.",
                "checklist": ["Check established constraints", "Use actual tool results"]
                if complex
                else [],
                "constraints": ["Use the latest budget"],
                "missing_information": [],
            }
        )
    )


class Script(MockBackend):
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []
        self.closed = False

    async def run(self, **request):
        self.requests.append(request)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response

    async def stream(self, **request):
        from yourmeow import StreamEvent

        response = await self.run(**request)
        yield StreamEvent(type="text_delta", delta=response.content)
        yield StreamEvent(type="completed", response=response)

    async def aclose(self):
        self.closed = True


def setup(
    responses=None,
    plans=None,
    mode="adaptive",
    enabled=True,
    limits=None,
):
    planner_backend = Script(plans or [decision()])
    executor = Script(responses or (AgentResponse(content="Hello"),))
    options = PlanningConfig(
        enabled=enabled,
        reasoning_mode=mode,
        model=ModelConfig(provider="mock", name="small-planner"),
    )
    runtime = LangGraphRuntime(limits, planner=PlanCat(planner_backend), planning=options)
    cfg = AgentConfig(
        name="Generic notebook",
        model=ModelConfig(
            provider="mock", name="executor", inference=InferenceOptions(thinking="off")
        ),
    )
    return YourMeow(config=cfg, backend=executor, runtime=runtime), planner_backend, executor


@pytest.mark.parametrize("streaming", [False, True])
async def test_exactly_once_and_separate_models_history_and_actual_tool_results(streaming):
    effects = []

    @tool
    def calculate(a: float) -> dict:
        """Compute a value."""
        effects.append(a)
        return {"result": a * 2}

    agent, planner, executor = setup(
        responses=(
            AgentResponse(
                content="",
                tool_calls=(ToolCallRequest(id="same", name="calculate", arguments={"a": 3}),),
            ),
            AgentResponse(content="6"),
        ),
        plans=[decision("on", complex=True)],
    )
    agent.get_tools = lambda: (calculate,)
    if streaming:
        events = [
            e
            async for e in agent.stream(
                "Calculate", history=[Message(role="user", content="Budget updated")]
            )
        ]
        result = events[-1].result
        assert [e.type for e in events].count("planner_started") == 1
        assert [e.type for e in events].count("planner_completed") == 1
        assert events[0].type == "run_started"
    else:
        result = await agent.run(
            "Calculate", history=[Message(role="user", content="Budget updated")]
        )
    assert len(planner.requests) == 1
    assert planner.requests[0]["tools"] == ()
    assert planner.requests[0]["config"].model.name == "small-planner"
    assert "available_tools" in planner.requests[0]["messages"][-1].content
    assert effects == [3]
    assert result.planning.decision.complexity == "complex"
    assert result.planning.applied_thinking == "on"
    assert all(
        r["config"].model.name == "executor" and r["config"].model.inference.thinking == "on"
        for r in executor.requests
    )
    assert executor.requests[1]["messages"][-1].role == "tool"
    assert '"result":6' in executor.requests[1]["messages"][-1].content
    assert "take precedence" in executor.requests[0]["messages"][1].content
    assert not any("PlanCat advisory" in m.content for m in result.messages)
    assert agent.config.model.inference.thinking == "off"


async def test_request_scoped_and_no_old_plans():
    agent, planner, executor = setup(
        responses=(AgentResponse(content="first"), AgentResponse(content="second")),
        plans=[decision("on"), decision("off")],
    )
    first = await agent.run("first")
    await agent.run("second", history=first.messages[1:])
    assert [r["config"].model.inference.thinking for r in executor.requests] == ["on", "off"]
    assert sum("PlanCat advisory" in m.content for m in executor.requests[1]["messages"]) == 1
    assert len(planner.requests) == 2


@pytest.mark.parametrize("mode", ["on", "off"])
@pytest.mark.parametrize("enabled", [True, False])
async def test_explicit_override_and_disabled(mode, enabled):
    agent, planner, executor = setup(
        mode=mode, enabled=enabled, plans=[decision("off" if mode == "on" else "on")]
    )
    result = await agent.run("Hello")
    assert len(planner.requests) == int(enabled)
    assert executor.requests[0]["config"].model.inference.thinking == mode
    assert result.planning.applied_thinking == mode
    if not enabled:
        assert len(executor.requests[0]["messages"]) == 2


@pytest.mark.parametrize(
    "response,reason",
    [
        (AgentResponse(content="not JSON"), "invalid_planner_output"),
        (AgentResponse(content="", finish_reason="length"), "output_budget_exhausted"),
        (
            AgentResponse(
                content="", tool_calls=(ToolCallRequest(id="bad", name="calculate", arguments={}),)
            ),
            "planner_requested_tools",
        ),
        (RuntimeError("sensitive details"), "RuntimeError"),
    ],
)
async def test_fallback_without_retry(response, reason):
    agent, planner, executor = setup(plans=[response])
    result = await agent.run("Hello")
    assert len(planner.requests) == len(executor.requests) == 1
    assert result.planning.status == "fallback"
    assert result.planning.fallback_reason == reason
    assert result.planning.applied_thinking == "on"
    assert executor.requests[0]["config"].model.inference.thinking == "on"
    assert agent.config.model.inference.thinking == "off"
    assert result.status == "completed"
    assert len(executor.requests[0]["messages"]) == 2


class Blocking(Script):
    def __init__(self):
        super().__init__([])
        self.entered = asyncio.Event()
        self.cancelled = False

    async def run(self, **request):
        self.entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            self.cancelled = True


async def test_planner_timeout_fallback():
    agent, _, executor = setup()
    blocking = Blocking()
    agent.runtime.planner = PlanCat(blocking)
    agent.runtime.planning = agent.runtime.planning.model_copy(update={"timeout_seconds": 0.01})
    result = await agent.run("hello")
    assert result.planning.fallback_reason == "planner_timeout"
    assert len(executor.requests) == 1 and blocking.cancelled
    assert result.planning.applied_thinking == "on"


@pytest.mark.parametrize("streaming", [True, False])
async def test_cancel_during_planning_never_starts_executor(streaming):
    agent, _, executor = setup()
    blocking = Blocking()
    agent.runtime.planner = PlanCat(blocking)

    async def consume():
        if streaming:
            async with aclosing(agent.stream("hello")) as events:
                async for _ in events:
                    pass
        else:
            await agent.run("hello")

    task = asyncio.create_task(consume())
    await blocking.entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert executor.requests == [] and blocking.cancelled


async def test_planning_consumes_overall_deadline():
    agent, _, executor = setup(limits=RuntimeConfig(max_execution_seconds=0.01))
    agent.runtime.planner = PlanCat(Blocking())
    result = await agent.run("hello")
    assert result.status == "limit_exceeded"
    assert result.error == "execution_timeout"
    assert not executor.requests
    assert result.planning.status == "cancelled"


async def test_owned_runtime_closes_planner_but_borrowed_does_not():
    agent, planner, _ = setup()
    agent.runtime.planner.owns_backend = True
    await agent.aclose()
    assert not planner.closed
    agent._owns_runtime = True
    agent._closed = False
    await agent.aclose()
    assert planner.closed


def test_adaptive_cannot_be_enabled_without_planner():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        PlanningConfig(
            enabled=False, reasoning_mode="adaptive", model=ModelConfig(provider="mock", name="p")
        )
    with pytest.raises(ValueError, match="backend"):
        LangGraphRuntime(
            planning=PlanningConfig(
                enabled=True,
                reasoning_mode="adaptive",
                model=ModelConfig(provider="mock", name="p"),
            )
        )


@pytest.mark.parametrize("mode", ["off", "metadata", "full"])
@pytest.mark.parametrize("streaming", [False, True])
async def test_recording_policy_and_restoration(tmp_path, mode, streaming):
    pytest.importorskip("aiosqlite")
    from yourmeow.sessions import RecordingPolicy, SessionService
    from yourmeow.sessions.export import export_session
    from yourmeow.sessions.sqlite import SQLiteRepository

    agent, planner, executor = setup(plans=[decision("on")])
    repo = SQLiteRepository(tmp_path / "recording.sqlite3")
    service = SessionService(repo)
    handle = await service.create("notebook", "Notebook", policy=RecordingPolicy(mode=mode))
    execution = service.execution(handle, agent, "hello")
    if streaming:
        events = [e async for e in execution.stream()]
        result = events[-1].result
    else:
        result = await execution.run()
    if mode == "off":
        assert await repo.list("runs") == []
    else:
        saved = await export_session(repo, handle.session.id)
        run = saved["runs"][0]
        assert len(run["model_invocations"]) == 1  # Planner separate from executor numbering.
        assert run["run"]["planning"]["applied_thinking"] == "on"
        assert run["run"]["model_config_snapshot"]["inference"]["thinking"] == "on"
        assert run["run"]["duration_seconds"] >= run["run"]["planning"]["duration_seconds"]
        assert ("Coordinate" in json.dumps(saved)) is False
        if mode == "metadata":
            assert "decision" not in run["run"]["planning"]
            assert "Simple request." not in json.dumps(saved)
            assert run["model_invocations"][0]["messages"] is None
        else:
            assert run["run"]["planning"]["decision"]["thinking"] == "on"
            assert any(
                "PlanCat advisory" in m["content"] for m in run["model_invocations"][0]["messages"]
            )
            assert not any("PlanCat advisory" in m["content"] for m in saved["messages"])
            # Reopening needs neither inference nor tools.
            await service.aclose()
            service = SessionService(SQLiteRepository(tmp_path / "recording.sqlite3"))
            restored = await service.attach(handle.session.id)
            assert restored.history == list(result.messages[1:])
            assert len(planner.requests) == len(executor.requests) == 1
    await service.aclose()


async def test_planner_secret_and_content_redacted_before_storage():
    from pydantic import SecretStr

    from yourmeow.sessions import MemoryRepository, RecordingPolicy, SessionService
    from yourmeow.sessions.export import export_session

    agent, _, _ = setup(plans=[decision()])
    secret = "test-private-planner-key"
    agent.runtime.planning = agent.runtime.planning.model_copy(
        update={
            "model": agent.runtime.planning.model.model_copy(update={"api_key": SecretStr(secret)})
        }
    )
    agent.runtime.planner.backend.responses = iter(
        [
            decision().model_copy(
                update={"content": decision().content.replace("Simple request.", secret)}
            )
        ]
    )
    repo = MemoryRepository()
    service = SessionService(repo)
    handle = await service.create("notebook", "Notebook", policy=RecordingPolicy(mode="full"))
    await service.execution(handle, agent, "hello").run()
    saved = json.dumps(await export_session(repo, handle.session.id))
    assert secret not in saved and "[REDACTED]" in saved
    await service.aclose()


async def test_unsupported_fallback_on_is_not_silently_changed_to_off():
    from yourmeow.llm.errors import CapabilityError

    agent, _, executor = setup(plans=[AgentResponse(content="invalid")])

    async def unavailable(**params):
        assert params["config"].model.inference.thinking == "on"
        raise CapabilityError("Unsupported")

    executor.run = unavailable
    result = await agent.run("hello")
    assert result.planning.applied_thinking == "on"
    assert result.planning.fallback_reason == "invalid_planner_output"
    assert result.status == "failed" and result.error == "CapabilityError"


@pytest.mark.parametrize("mode", ["on", "off"])
async def test_explicit_override_wins_even_when_planning_fails(mode):
    agent, planner, executor = setup(mode=mode, plans=[AgentResponse(content="invalid")])
    result = await agent.run("hello")
    assert len(planner.requests) == 1
    assert result.planning.applied_thinking == mode
    assert executor.requests[0]["config"].model.inference.thinking == mode


async def test_schema_capability_is_optional_and_never_supplies_domain_tools():
    agent, planner, _ = setup()
    observed = []
    planner.supports_structured_output = lambda model: True

    async def structured(**request):
        observed.append(request)
        return decision("off")

    planner.run_structured = structured
    result = await agent.run("Hello")
    assert len(observed) == 1
    assert "tools" not in observed[0]
    assert observed[0]["schema"]["properties"]["thinking"]["enum"] == ["off", "on"]
    assert result.planning.output_format == "json_schema"
    assert not planner.requests


async def test_fallback_on_does_not_leak_to_next_valid_off_run():
    agent, planner, executor = setup(
        responses=[AgentResponse(content="first"), AgentResponse(content="second")],
        plans=[AgentResponse(content="invalid"), decision("off")],
    )
    a = await agent.run("first")
    b = await agent.run("second")
    assert a.planning.fallback_reason == "invalid_planner_output"
    assert a.planning.applied_thinking == "on"
    assert b.planning.status == "completed" and b.planning.applied_thinking == "off"
    assert len(planner.requests) == 2
    assert [r["config"].model.inference.thinking for r in executor.requests] == ["on", "off"]


async def test_litellm_structured_request_has_schema_and_no_tool_definitions(monkeypatch):
    pytest.importorskip("litellm")
    from unittest.mock import AsyncMock

    from yourmeow.backends.litellm import LiteLLMBackend
    from yourmeow.llm.errors import ConfigurationError
    from yourmeow.planning import PlanDecision

    backend = LiteLLMBackend(max_retries=0)
    transport = AsyncMock(
        return_value={
            "choices": [{"message": {"content": decision().content}, "finish_reason": "stop"}]
        }
    )
    monkeypatch.setattr(backend._llm, "acompletion", transport)
    cfg = AgentConfig(
        name="Planner",
        model=ModelConfig(
            provider="lmstudio", name="any-planner", base_url="http://127.0.0.1:1234/v1"
        ),
    )
    await backend.run_structured(
        config=cfg,
        messages=(Message(role="user", content="hello"),),
        schema=PlanDecision.model_json_schema(),
    )
    request = transport.call_args.kwargs
    assert request["response_format"]["type"] == "json_schema"
    assert request["response_format"]["json_schema"]["schema"] == PlanDecision.model_json_schema()
    assert "tools" not in request and "tool_choice" not in request
    assert request["num_retries"] == 0
    with pytest.raises(ConfigurationError):
        await backend.run_structured(
            config=cfg.model_copy(
                update={"model": ModelConfig(provider="mock", name="unsupported")}
            ),
            messages=(),
            schema={},
        )
    await backend.aclose()


async def test_concurrent_requests_keep_independent_reasoning_and_plans():
    class ConcurrentPlanner(MockBackend):
        async def run(self, **request):
            payload = json.loads(request["messages"][-1].content)
            latest = payload["conversation"][-1]["content"]
            await asyncio.sleep(0.01)
            return decision("on" if latest == "one" else "off")

    class EchoConfig(MockBackend):
        async def run(self, **request):
            await asyncio.sleep(0.01)
            return AgentResponse(content=request["config"].model.inference.thinking)

    agent, _, _ = setup()
    agent.runtime.planner = PlanCat(ConcurrentPlanner())
    agent.backend = EchoConfig()
    one, two = await asyncio.gather(agent.run("one"), agent.run("two"))
    assert one.response.content == "on" and two.response.content == "off"
    assert one.planning.applied_thinking == "on" and two.planning.applied_thinking == "off"
    assert one.run_id != two.run_id
    assert agent.config.model.inference.thinking == "off"


async def test_valid_json_with_invalid_schema_also_falls_back_on():
    bad = AgentResponse(
        content=json.dumps(
            {
                "complexity": "simple",
                "thinking": "prose instead of enum",
                "justification": "wrong shape",
                "checklist": [["nested"]],
                "constraints": [],
                "missing_information": [],
            }
        )
    )
    agent, planner, executor = setup(plans=[bad])
    result = await agent.run("hello")
    assert result.planning.fallback_reason == "invalid_planner_output"
    assert result.planning.applied_thinking == "on"
    assert len(planner.requests) == len(executor.requests) == 1

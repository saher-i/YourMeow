"""Public session behavior across real graph execution and both repository implementations."""

import asyncio
from contextlib import aclosing
from datetime import timedelta

import pytest
from pydantic import SecretStr, ValidationError

pytest.importorskip("langgraph")
pytest.importorskip("aiosqlite")
from tests.test_runtime import Script, add, call
from yourmeow import AgentConfig, AgentResponse, MockBackend, ModelConfig, YourMeow
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime.models import RuntimeConfig
from yourmeow.sessions import (
    MemoryRepository,
    RecordingPolicy,
    SessionBusy,
    SessionService,
    StorageError,
)
from yourmeow.sessions.export import export_session, invocation_jsonl, json_export, replay
from yourmeow.sessions.models import Run, Session, Turn, now
from yourmeow.sessions.sqlite import SQLiteRepository


@pytest.fixture(params=["memory", "sqlite"])
async def repo(request, tmp_path):
    repository = (
        MemoryRepository()
        if request.param == "memory"
        else SQLiteRepository(tmp_path / "sessions.sqlite3")
    )
    await repository.open()
    yield repository
    await repository.aclose()


class Agent(YourMeow):
    def get_tools(self):
        return [add]


def agent(backend=None, limits=None, key=None):
    return Agent(
        config=AgentConfig(
            name="Example", model=ModelConfig(provider="mock", name="script", api_key=key)
        ),
        backend=backend or MockBackend(),
        runtime=LangGraphRuntime(limits),
    )


async def test_roundtrip_trace_export_replay_and_context(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    backend = Script(
        [
            AgentResponse(content="first", tool_calls=(call("reused"), call("second"))),
            AgentResponse(content="", tool_calls=(call("reused"),)),
            AgentResponse(content="done"),
        ]
    )
    result = await service.execution(handle, agent(backend), "go").run()
    assert result.status == "completed"
    saved = await export_session(repo, handle.session.id)
    run = saved["runs"][0]
    assert len(run["model_invocations"]) == 3 and len(run["tool_executions"]) == 3
    assert len({t["id"] for t in run["tool_executions"]}) == 3
    assert [t["tool_call_id"] for t in run["tool_executions"]].count("reused") == 2
    assert run["model_invocations"][1]["messages"][-1]["role"] == "tool"
    assert "sum" in run["model_invocations"][1]["messages"][-1]["content"]
    assert run["run"]["prompt_fingerprint"] and run["run"]["tool_fingerprints"]["add"]
    assert run["run"]["usage"]["total_tokens"] is None
    assert run["run"]["recording_status"] == "complete"
    assert len(saved["messages"]) == len(result.messages) - 1
    assert sum(m["role"] == "system" for m in saved["messages"]) == 0
    assert saved["turns"][0]["final_response"]["content"] == "done"
    before = json_export(saved)
    events = [e async for e in replay(repo, result.run_id)]
    assert [e.sequence for e in events] == list(range(1, len(events) + 1))
    assert json_export(await export_session(repo, handle.session.id)) == before
    assert len(invocation_jsonl(saved).splitlines()) == 3
    restored = await service.attach(handle.session.id)
    next_backend = Script([AgentResponse(content="followup")])
    await service.execution(restored, agent(next_backend), "again").run()
    assert next_backend.inputs[0][-2].content == "done"
    assert len(await repo.list("turns", parent_id=handle.session.id)) == 2
    await service.aclose()


@pytest.mark.parametrize("mode", ["off", "metadata", "full"])
async def test_modes_and_streaming(repo, mode):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode=mode))
    execution = service.execution(handle, agent(), "private prompt")
    events = [e async for e in execution.stream()]
    assert events[-1].type == "run_completed"
    rows = await repo.list("sessions")
    if mode == "off":
        assert rows == [] and execution.recording_status == "off"
    else:
        data = await export_session(repo, handle.session.id)
        serialized = json_export(data)
        assert ("private prompt" in serialized) == (mode == "full")
        assert data["session"]["restorable"] == (mode == "full")
        if mode == "metadata":
            assert (await service.attach(handle.session.id)).readonly
            assert data["messages"] == []
            assert data["runs"][0]["model_invocations"][0]["messages"] is None
    await service.aclose()


async def test_redaction_before_storage_and_exports(repo):
    service = SessionService(repo)
    key = "super-private-api-value"
    policy = RecordingPolicy(mode="full", patterns=(r"person@example\.com",))
    handle = await service.create("example", "Example", policy=policy)
    backend = Script([AgentResponse(content=f"email person@example.com and {key}")])
    await service.execution(handle, agent(backend, key=SecretStr(key)), f"hello {key}").run()
    serialized = json_export(await export_session(repo, handle.session.id))
    assert key not in serialized and "person@example.com" not in serialized
    assert "[REDACTED]" in serialized
    assert not (await service.attach(handle.session.id)).session.restorable
    assert "api_key" not in (await repo.list("runs"))[0].model_config_snapshot
    await service.aclose()


async def test_fail_cancel_limit_leave_active_context_unchanged(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    await service.execution(handle, agent(), "original").run()
    original = await repo.history(handle.session.id)

    class Broken(MockBackend):
        async def run(self, **kwargs):
            raise ConnectionError("confidential exception")

    failed = await service.execution(handle, agent(Broken()), "failed").run()
    assert failed.status == "failed"
    limited = await service.execution(
        handle,
        agent(
            Script([AgentResponse(content="", tool_calls=(call(),))]),
            RuntimeConfig(max_model_calls=1),
        ),
        "limited",
    ).run()
    assert limited.status == "limit_exceeded"
    entered = asyncio.Event()

    class Waiting(MockBackend):
        async def stream(self, **kwargs):
            entered.set()
            await asyncio.sleep(30)
            yield

    execution = service.execution(handle, agent(Waiting()), "cancelled")

    async def consume():
        async for _ in execution.stream():
            pass

    task = asyncio.create_task(consume())
    await asyncio.wait_for(entered.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await repo.history(handle.session.id) == original
    data = await export_session(repo, handle.session.id)
    assert [r["run"]["status"] for r in data["runs"]] == [
        "completed",
        "failed",
        "limit_exceeded",
        "cancelled",
    ]
    assert data["runs"][-1]["model_invocations"][0]["status"] == "cancelled"
    assert data["runs"][-1]["runtime_events"][-1]["type"] == "run_cancelled"
    assert "confidential exception" not in json_export(data)
    await service.aclose()


async def test_repository_pagination_tasks_atomicity_and_delete(repo):
    service = SessionService(repo)
    handles = [
        await service.create(str(i % 2), "Example", policy=RecordingPolicy(mode="full"))
        for i in range(4)
    ]
    assert len(await repo.list("sessions", agent_id="0")) == 2
    assert len(await repo.list("sessions", limit=1, offset=1)) == 1
    with pytest.raises(ValueError):
        await repo.list("sessions", limit=0)
    task = await service.create_task(
        handles[0].session.id, objective="add", constraints={"limit": 2}
    )
    await service.execution(handles[0], agent(), "go", task_id=task.id).run()
    assert (await repo.list("turns", parent_id=handles[0].session.id))[0].task_id == task.id
    with pytest.raises(StorageError):
        await service.execution(handles[1], agent(), "go", task_id=task.id).run()
    assert await repo.list("runs", parent_id=handles[1].session.id) == []
    await service.rename(handles[0].session.id, "Renamed")
    assert (await repo.get("sessions", handles[0].session.id)).title == "Renamed"
    await repo.delete(handles[0].session.id)
    assert await repo.get("tasks", task.id) is None
    assert await repo.list("runtime_events") == []
    await service.aclose()


async def test_concurrent_sessions_and_busy_guard(repo):
    service = SessionService(repo)
    handles = [
        await service.create(str(i), "Example", policy=RecordingPolicy(mode="full"))
        for i in range(2)
    ]
    results = await asyncio.gather(
        *(service.execution(h, agent(), str(i)).run() for i, h in enumerate(handles))
    )
    assert results[0].run_id != results[1].run_id
    assert (await repo.history(handles[0].session.id))[0].content == "0"
    service.active.add(handles[0].session.id)
    with pytest.raises(SessionBusy):
        await service.execution(handles[0], agent(), "duplicate").run()
    service.active.clear()
    await service.aclose()


async def test_duplicate_events_and_terminal_transition(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    execution = service.execution(handle, agent(), "go")
    events = [e async for e in execution.stream()]
    count = len(await repo.list("runtime_events", parent_id=execution.result.run_id))
    await execution.recorder(events[-1])
    assert len(await repo.list("runtime_events", parent_id=execution.result.run_id)) == count
    run = await repo.get("runs", execution.result.run_id)
    run.status = "failed"
    with pytest.raises(StorageError, match="Terminal"):
        await repo.save(run)
    await service.aclose()


async def test_recording_failure_is_separate_from_success(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    original = repo.save

    async def broken(*args, **kwargs):
        raise StorageError("disk unavailable")

    repo.save = broken
    execution = service.execution(handle, agent(), "go")
    result = await execution.run()
    assert result.status == "completed" and execution.warning == "recording_finalization_failed"
    assert execution.recording_status == "failed"
    repo.save = original
    await service.aclose()


async def test_sqlite_reopen_recovery_and_writer_lease(tmp_path):
    path = tmp_path / "sessions.sqlite3"
    repo = SQLiteRepository(path)
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    await service.execution(handle, agent(), "persisted").run()
    # Simulate a process that recorded run initialization but never finalized.
    turn = Turn(session_id=handle.session.id, run_id="crash", sequence=2)
    run = Run(
        id="crash",
        session_id=handle.session.id,
        turn_id=turn.id,
        agent_id="example",
        agent_version="1",
        prompt_fingerprint="hash",
    )
    await repo.begin(handle.session, turn, run)
    competing = SessionService(SQLiteRepository(path))
    with pytest.raises(SessionBusy):
        await competing.start()
    await service.aclose()
    reopened = SQLiteRepository(path)
    restored = SessionService(reopened)
    await restored.start()
    assert (await reopened.get("runs", "crash")).status == "interrupted"
    assert (await restored.attach(handle.session.id)).history[-1].content == "Example: persisted"
    async with reopened.connection.execute("PRAGMA journal_mode") as cursor:
        assert (await cursor.fetchone())[0] == "wal"
    async with reopened.connection.execute("PRAGMA foreign_keys") as cursor:
        assert (await cursor.fetchone())[0] == 1
    await restored.aclose()


async def test_retention_is_explicit(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="metadata"))
    handle.session.updated_at = now() - timedelta(days=30)
    await repo.save(handle.session)
    assert len(await repo.list("sessions")) == 1
    assert await service.cleanup(retention_days=10) == 1
    await service.aclose()


async def test_early_stream_close_records_cancellation(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    execution = service.execution(handle, agent(), "go")
    async with aclosing(execution.stream()) as events:
        assert (await anext(events)).type == "run_started"
    assert (await repo.list("runs", parent_id=handle.session.id))[0].status == "cancelled"
    await service.aclose()


def test_policy_validation_and_utc():
    with pytest.raises(ValidationError):
        Session(agent_id="x", agent_name="X", created_at="2026-01-01T00:00:00")
    with pytest.raises(ValidationError):
        RecordingPolicy(mode="invalid")
    policy = RecordingPolicy(mode="full")
    data, changed = policy.clean({"arguments": {"password": "private"}})
    assert changed and data["arguments"]["password"] == "[REDACTED]"


async def test_usage_missing_metrics_and_model_provenance(repo):
    from yourmeow import TokenUsage

    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    backend = Script(
        [
            AgentResponse(
                content="",
                tool_calls=(call(),),
                usage=TokenUsage(prompt_tokens=4, completion_tokens=2, total_tokens=6),
                model="reported-v1",
            ),
            AgentResponse(
                content="done",
                usage=TokenUsage(prompt_tokens=7, completion_tokens=None, total_tokens=None),
                model="reported-v2",
            ),
        ]
    )
    result = await service.execution(handle, agent(backend), "go").run()
    run = await repo.get("runs", result.run_id)
    assert run.usage.prompt_tokens == 11 and run.usage.completion_tokens is None
    assert not run.usage_complete
    invocations = await repo.list("model_invocations", parent_id=result.run_id)
    assert invocations[0].actual_model == "reported-v1"
    assert invocations[0].duration_seconds >= 0
    assert invocations[0].time_to_first_token_seconds is None
    await service.aclose()


async def test_recorder_failure_recovers_terminal_with_partial_status(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    original = repo.save
    calls = 0

    async def intermittent(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise StorageError("write failure")
        return await original(*args, **kwargs)

    repo.save = intermittent
    execution = service.execution(handle, agent(), "go")
    result = await execution.run()
    assert result.status == "completed" and execution.recording_status == "partial"
    assert (await repo.get("runs", result.run_id)).recording_status == "partial"
    repo.save = original
    await service.aclose()


async def test_current_context_reloaded_between_handles_and_deleted_session_not_resurrected(repo):
    service = SessionService(repo)
    first = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    second = await service.attach(first.session.id)
    await service.execution(first, agent(), "first").run()
    backend = Script([AgentResponse(content="second")])
    await service.execution(second, agent(backend), "next").run()
    assert backend.inputs[0][-2].content == "Example: first"
    await repo.delete(first.session.id)
    with pytest.raises(StorageError, match="deleted"):
        await service.execution(first, agent(), "do not recreate").run()
    assert await repo.list("sessions") == []
    await service.aclose()


async def test_sqlite_newer_schema_locked_transaction_and_rollback(tmp_path):
    import sqlite3

    path = tmp_path / "locked.sqlite3"
    repo = SQLiteRepository(path, busy_timeout_ms=10)
    await repo.open()
    session = Session(agent_id="example", agent_name="Example", recording_mode="full")
    await repo.save(session)
    lock = sqlite3.connect(path, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(StorageError, match="transaction failed"):
            await repo.save(session)
    finally:
        lock.rollback()
        lock.close()
    invalid = Turn(session_id="missing", run_id="none", sequence=1)
    with pytest.raises(StorageError):
        await repo.save(session.model_copy(update={"title": "should rollback"}), invalid)
    assert (await repo.get("sessions", session.id)).title == "Untitled conversation"
    await repo.connection.execute("PRAGMA user_version=99")
    await repo.aclose()
    with pytest.raises(StorageError, match="schema version"):
        await SQLiteRepository(path).open()


async def test_json_tool_message_redaction_and_policy_missing_content(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))

    class SecretBackend(Script):
        pass

    from yourmeow import ToolCallRequest
    from yourmeow.tools import tool

    @tool
    def credentials(password: str) -> dict:
        """Return only a non-sensitive result."""
        return {"password": password, "ok": True}

    class SecretAgent(Agent):
        def get_tools(self):
            return [credentials]

    backend = SecretBackend(
        [
            AgentResponse(
                content="",
                tool_calls=(
                    ToolCallRequest(
                        id="id",
                        name="credentials",
                        arguments={"password": "unlisted-sensitive-password"},
                    ),
                ),
            ),
            AgentResponse(content="done"),
        ]
    )
    configured = SecretAgent(config=agent().config, backend=backend, runtime=LangGraphRuntime())
    await service.execution(handle, configured, "go").run()
    output = json_export(await export_session(repo, handle.session.id))
    assert "unlisted-sensitive-password" not in output
    assert (await service.attach(handle.session.id)).readonly
    await service.aclose()


async def test_partial_stream_and_tool_cancellation_records(repo):
    from yourmeow import StreamEvent, ToolCallRequest
    from yourmeow.tools import tool

    service = SessionService(repo)
    partial = asyncio.Event()

    class Partial(MockBackend):
        async def stream(self, **kwargs):
            yield StreamEvent(type="text_delta", delta="provisional text")
            partial.set()
            await asyncio.sleep(30)

    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))

    async def consume(execution):
        async for _ in execution.stream():
            pass

    execution = service.execution(handle, agent(Partial()), "partial")
    task = asyncio.create_task(consume(execution))
    await asyncio.wait_for(partial.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    data = await export_session(repo, handle.session.id)
    assert "provisional text" in json_export(data)
    assert data["messages"] == []
    entered = asyncio.Event()

    @tool
    async def waiting() -> str:
        """Wait for cancellation."""
        entered.set()
        await asyncio.sleep(30)
        return "done"

    class ToolAgent(Agent):
        def get_tools(self):
            return [waiting, add]

    backend = Script(
        [
            AgentResponse(
                content="",
                tool_calls=(
                    ToolCallRequest(id="slow", name="waiting", arguments={}),
                    call("never"),
                ),
            )
        ]
    )
    tool_agent = ToolAgent(config=agent().config, backend=backend, runtime=LangGraphRuntime())
    execution = service.execution(handle, tool_agent, "cancel tool")
    task = asyncio.create_task(execution.run())
    await asyncio.wait_for(entered.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    data = await export_session(repo, handle.session.id)
    assert len(data["runs"][-1]["tool_executions"]) == 1
    assert data["runs"][-1]["tool_executions"][0]["status"] == "cancelled"
    await service.aclose()


async def test_cancellation_during_terminal_persistence_keeps_actual_completion(repo):
    service = SessionService(repo)
    handle = await service.create("example", "Example", policy=RecordingPolicy(mode="full"))
    entered, release = asyncio.Event(), asyncio.Event()
    original = repo.save

    async def slow_terminal(*records, **kwargs):
        if any(isinstance(r, Run) and r.status == "completed" for r in records):
            entered.set()
            await release.wait()
        await original(*records, **kwargs)

    repo.save = slow_terminal
    execution = service.execution(handle, agent(), "completed before cancellation")
    task = asyncio.create_task(execution.run())
    await asyncio.wait_for(entered.wait(), 2)
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    saved = await repo.list("runs", parent_id=handle.session.id)
    assert saved[0].status == "completed" and saved[0].recording_status == "complete"
    assert (await repo.history(handle.session.id))[-1].role == "assistant"
    repo.save = original
    await service.aclose()


@pytest.mark.parametrize("mode", ["full", "metadata", "off"])
async def test_inference_measurements_record_without_content_leak(repo, mode):
    from yourmeow.inference import ProfilingBackend
    from yourmeow.inference.normalization import provider_metrics

    metrics = provider_metrics(
        {"usage": {"completion_tokens": 2, "completion_tokens_details": {"reasoning_tokens": 0}}}
    )
    backend = ProfilingBackend(
        Script([AgentResponse(content="private output", inference_metrics=metrics)])
    )
    service = SessionService(repo)
    handle = await service.create("notebook", "Notebook", policy=RecordingPolicy(mode=mode))
    result = await service.execution(handle, agent(backend), "private input").run()
    assert result.status == "completed"
    if mode == "off":
        assert await repo.list("sessions") == []
    else:
        saved = await export_session(repo, handle.session.id)
        invocation = saved["runs"][0]["model_invocations"][0]
        assert invocation["inference_metrics"]["values"]["reasoning_tokens"]["value"] == 0
        assert ("private output" in json_export(saved)) == (mode == "full")
    await service.aclose()


async def test_exhausted_reasoning_budget_is_failed_not_active_context(repo):
    service = SessionService(repo)
    handle = await service.create("notebook", "Notebook", policy=RecordingPolicy(mode="full"))
    result = await service.execution(
        handle, agent(Script([AgentResponse(content="", finish_reason="length")])), "question"
    ).run()
    assert result.status == "failed" and result.error == "output_budget_exhausted"
    saved = await export_session(repo, handle.session.id)
    invocation = saved["runs"][0]["model_invocations"][0]
    assert invocation["status"] == "failed" and invocation["error"] == "output_budget_exhausted"
    assert saved["messages"] == []
    await service.aclose()

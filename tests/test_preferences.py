"""Preference behavior against real model-only boundaries and both storage implementations."""

import asyncio
import json
import sqlite3
from contextlib import asynccontextmanager

import pytest
from pydantic import SecretStr

from yourmeow import (
    AgentConfig,
    AgentResponse,
    Message,
    MockBackend,
    ModelConfig,
    ToolCallRequest,
    ToolDefinition,
    YourMeow,
)
from yourmeow.preferences import MemoryPreferenceRepository, PreferenceService
from yourmeow.preferences.export import export_dataset
from yourmeow.sessions import (
    MemoryRepository,
    RecordingPolicy,
    SessionBusy,
    SessionService,
    StorageError,
)

MODEL = ModelConfig(provider="mock", name="one")


@pytest.fixture(params=["memory", "sqlite"])
async def services(request, tmp_path):
    if request.param == "sqlite":
        pytest.importorskip("aiosqlite")
        from yourmeow.preferences.sqlite import SQLitePreferenceRepository
        from yourmeow.sessions.sqlite import SQLiteRepository

        source = SQLiteRepository(tmp_path / "preferences.sqlite3")
        session_service = SessionService(source)
        await session_service.start()
        repository = SQLitePreferenceRepository(source)
    else:
        source = MemoryRepository()
        session_service = SessionService(source)
        await session_service.start()
        repository = MemoryPreferenceRepository(source)
    service = PreferenceService(repository, sources=source)
    await service.start()
    yield session_service, service
    await service.aclose()
    await session_service.aclose()


async def prepared(service, *, tools=(), synthetic=False):
    dataset = await service.create_dataset("Generic preferences", synthetic=synthetic)
    example = await service.create_custom(
        dataset.id,
        agent_id="generic",
        agent_name="Generic",
        messages=[
            Message(role="system", content="Ask about missing constraints."),
            Message(role="user", content="My bill is $90."),
        ],
        tools=tools,
    )
    comparison = await service.create_comparison(
        example.id, MODEL, MODEL.model_copy(update={"temperature": 0.8})
    )
    return dataset, example, comparison


def factory(responses, inputs=None):
    responses = iter(responses)

    @asynccontextmanager
    async def lease(agent_id, model):
        response = next(responses)

        class Backend(MockBackend):
            async def run(self, **kwargs):
                if inputs is not None:
                    inputs.append(kwargs)
                if isinstance(response, Exception):
                    raise response
                if response == "wait":
                    await asyncio.sleep(30)
                return response

        yield Backend()

    return lease


async def test_same_context_independent_configs_no_tool_execution_and_blind_order(
    services, monkeypatch
):
    _, service = services
    monkeypatch.setattr("secrets.SystemRandom.shuffle", lambda self, values: values.reverse())
    tool = ToolDefinition(
        name="calculate_savings", description="Only a schema", input_schema={"type": "object"}
    )
    dataset, example, comparison = await prepared(service, tools=(tool,))
    inputs = []
    proposed = ToolCallRequest(
        id="call", name="calculate_savings", arguments={"current_bill": 90, "target_bill": 0}
    )
    await service.generate(
        comparison.id,
        factory(
            [
                AgentResponse(content="", tool_calls=(proposed,)),
                AgentResponse(content="What rate are you targeting?"),
            ],
            inputs,
        ),
    )
    assert inputs[0]["messages"] == inputs[1]["messages"] == example.messages
    assert inputs[0]["tools"] == inputs[1]["tools"] == example.tools
    assert inputs[0]["messages"] is not inputs[1]["messages"]
    assert (
        inputs[0]["config"].model.temperature is None
        and inputs[1]["config"].model.temperature == 0.8
    )
    # No callable/agent/runtime is supplied anywhere to the generator.
    assert not hasattr(inputs[0]["tools"][0], "function")
    stored = await service.required("preference_comparisons", comparison.id)
    assert stored.display_order == tuple(reversed(stored.candidate_ids))
    chosen = stored.display_order[0]
    label = await service.label(
        stored.id,
        outcome="preferred",
        chosen_candidate_id=chosen,
        reason="Clarifies missing target",
    )
    assert label.chosen_candidate_id == comparison.candidate_ids[1]
    assert (
        label.rejected_candidate_id == comparison.candidate_ids[0] and label.label_source == "human"
    )
    native = await export_dataset(service, dataset.id)
    record = json.loads(native["jsonl"])
    assert record["rejected"]["tool_calls"][0]["arguments"]["target_bill"] == 0
    dpo = await export_dataset(service, dataset.id, format="dpo")
    assert dpo["statistics"]["exclusion_reasons"] == {"tool_context_not_supported": 1}
    assert (
        await service.required("preference_comparisons", comparison.id)
    ).display_order == stored.display_order


async def test_label_revision_cas_counts_and_native_dpo(services):
    _, service = services
    dataset, example, comparison = await prepared(service)
    await service.generate(
        comparison.id,
        factory(
            [
                AgentResponse(content="Clarifying question"),
                AgentResponse(content="Unsupported assumption"),
            ]
        ),
    )
    label = await service.label(
        comparison.id,
        outcome="preferred",
        chosen_candidate_id=comparison.candidate_ids[0],
        tags=("context_grounding",),
    )
    payload = await export_dataset(service, dataset.id, format="dpo")
    row = json.loads(payload["jsonl"])
    assert row["prompt"] == [{"role": m.role, "content": m.content} for m in example.messages]
    assert row["chosen"] == [{"role": "assistant", "content": "Clarifying question"}]
    assert row["rejected"][0]["content"] == "Unsupported assumption"
    with pytest.raises(SessionBusy):
        await service.label(comparison.id, outcome="tie", expected_revision=0)
    updated = await service.label(
        comparison.id,
        outcome="preferred",
        chosen_candidate_id=comparison.candidate_ids[1],
        expected_revision=label.revision,
    )
    assert (
        updated.revision == 2
        and updated.history[0].chosen_candidate_id == comparison.candidate_ids[0]
    )
    counts = (await service.summary(dataset.id))["counts"]
    assert counts["comparisons"] == counts["preferred"] == 1
    assert (
        json.loads((await export_dataset(service, dataset.id, format="dpo"))["jsonl"])["chosen"][0][
            "content"
        ]
        == "Unsupported assumption"
    )
    await service.label(comparison.id, outcome="tie", expected_revision=2)
    assert (await export_dataset(service, dataset.id))["statistics"]["exclusion_reasons"] == {
        "tie": 1
    }


async def test_failure_cancellation_regeneration_identity_and_partial_success(services):
    _, service = services
    dataset, _, comparison = await prepared(service)
    await service.generate(
        comparison.id,
        factory([AgentResponse(content="preserved"), ConnectionError("secret exception")]),
    )
    success = await service.required("preference_candidates", comparison.candidate_ids[0])
    failed = await service.required("preference_candidates", comparison.candidate_ids[1])
    assert (
        success.status == "completed"
        and failed.status == "failed"
        and failed.error == "ConnectionError"
    )
    assert "secret exception" not in failed.model_dump_json()
    with pytest.raises(ValueError, match="Incomplete"):
        await service.label(comparison.id, outcome="preferred", chosen_candidate_id=success.id)
    revised = await service.regenerate(comparison.id, failed.id)
    assert revised.candidate_ids[0] == success.id and revised.candidate_ids[1] != failed.id
    await service.generate(revised.id, factory([AgentResponse(content="new response")]))
    assert (await service.required("preference_candidates", failed.id)).status == "failed"
    _, _, pending = await prepared(service)
    service.start_generation(pending.id, factory(["wait", "wait"]))
    while (await service.required("preference_comparisons", pending.id)).status != "generating":
        await asyncio.sleep(0)
    await service.cancel(pending.id)
    assert (await service.required("preference_comparisons", pending.id)).status == "cancelled"
    for identifier in pending.candidate_ids:
        assert (await service.required("preference_candidates", identifier)).status == "cancelled"
    await service.delete_dataset(dataset.id)
    assert await service.repository.get("preference_candidates", success.id) is None


async def test_synthetic_identical_duplicate_and_incomplete_export(services):
    _, service = services
    dataset, example, comparison = await prepared(service, synthetic=True)
    await service.generate(
        comparison.id, factory([AgentResponse(content="one"), AgentResponse(content="two")])
    )
    await service.label(
        comparison.id, outcome="preferred", chosen_candidate_id=comparison.candidate_ids[0]
    )
    assert (await export_dataset(service, dataset.id))["statistics"]["exclusion_reasons"] == {
        "synthetic_verification": 1
    }
    assert (await export_dataset(service, dataset.id, include_synthetic=True))["statistics"][
        "exported_strict_preferences"
    ] == 1
    another = await service.create_comparison(example.id, MODEL, MODEL)
    await service.generate(
        another.id, factory([AgentResponse(content="one"), AgentResponse(content="two")])
    )
    await service.label(
        another.id, outcome="preferred", chosen_candidate_id=another.candidate_ids[0]
    )
    exported = await export_dataset(service, dataset.id, include_synthetic=True)
    assert exported["statistics"]["exclusion_reasons"] == {"duplicate_pair": 1}
    assert exported == await export_dataset(service, dataset.id, include_synthetic=True)
    identical = await service.create_comparison(example.id, MODEL, MODEL)
    await service.generate(
        identical.id, factory([AgentResponse(content="same"), AgentResponse(content="same")])
    )
    await service.label(
        identical.id, outcome="preferred", chosen_candidate_id=identical.candidate_ids[0]
    )
    assert (
        "identical_outputs"
        in (await export_dataset(service, dataset.id, include_synthetic=True))["statistics"][
            "exclusion_reasons"
        ]
    )


async def test_exact_recorded_source_original_candidate_and_cascading_delete(services):
    session_service, service = services
    pytest.importorskip("langgraph")
    from yourmeow.runtime.graph import LangGraphRuntime

    handle = await session_service.create("generic", "Generic", policy=RecordingPolicy(mode="full"))
    agent = YourMeow(
        config=AgentConfig(name="Generic", model=MODEL),
        backend=MockBackend(),
        runtime=LangGraphRuntime(),
    )
    result = await session_service.execution(handle, agent, "recorded input").run()
    invocation = (await service.sources.list("model_invocations", parent_id=result.run_id))[0]
    dataset = await service.create_dataset("Source derived")
    example = await service.create_from_invocation(dataset.id, invocation.id)
    assert example.messages == invocation.messages
    assert all(m.content != invocation.response.content for m in example.messages)
    comparison = await service.create_comparison(example.id, MODEL, MODEL, original_a=True)
    inputs = []
    await service.generate(comparison.id, factory([AgentResponse(content="alternative")], inputs))
    assert len(inputs) == 1
    assert (
        await service.required("preference_candidates", comparison.candidate_ids[0])
    ).source == "recorded"
    label = await service.label(
        comparison.id, outcome="preferred", chosen_candidate_id=comparison.candidate_ids[1]
    )
    await session_service.repository.delete(handle.session.id)
    assert await service.repository.get("preference_labels", label.id) is None
    assert await service.repository.get("preference_examples", example.id) is None
    assert await service.repository.get("preference_comparisons", comparison.id) is None
    assert (await service.summary(dataset.id))["counts"]["comparisons"] == 0


async def test_redaction_policy_and_no_ai_judging(services):
    _, service = services
    dataset = await service.create_dataset(
        "Private", policy=RecordingPolicy(mode="full", secrets=(SecretStr("private-key-value"),))
    )
    with pytest.raises(ValueError, match="redaction"):
        await service.create_custom(
            dataset.id,
            agent_id="generic",
            agent_name="Generic",
            messages=[Message(role="user", content="private-key-value")],
        )
    example = await service.create_custom(
        dataset.id,
        agent_id="generic",
        agent_name="Generic",
        messages=[Message(role="user", content="safe prompt")],
    )
    comparison = await service.create_comparison(example.id, MODEL, MODEL)
    await service.generate(
        comparison.id,
        factory([AgentResponse(content="private-key-value"), AgentResponse(content="clean")]),
    )
    candidate = await service.required("preference_candidates", comparison.candidate_ids[0])
    assert candidate.content_redacted and "private-key-value" not in candidate.model_dump_json()
    with pytest.raises(ValueError, match="Automated"):
        await service.label(comparison.id, outcome="skip", label_source="ai")
    await service.label(
        comparison.id, outcome="preferred", chosen_candidate_id=comparison.candidate_ids[1]
    )
    assert (await export_dataset(service, dataset.id))["statistics"]["exclusion_reasons"] == {
        "redacted_candidate": 1
    }


async def test_m4_schema_migrates_without_data_loss_and_reopens(tmp_path):
    pytest.importorskip("aiosqlite")
    from yourmeow.preferences.sqlite import SQLitePreferenceRepository
    from yourmeow.sessions.models import Session
    from yourmeow.sessions.sqlite import SCHEMA, SQLiteRepository

    path = tmp_path / "m4.sqlite3"
    row = Session(agent_id="old", agent_name="Old", recording_mode="full")
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO sessions VALUES (?,?,?,?)",
        (row.id, row.agent_id, row.updated_at.isoformat(), row.model_dump_json()),
    )
    conn.commit()
    conn.close()
    source = SQLiteRepository(path)
    service = PreferenceService(SQLitePreferenceRepository(source), sources=source)
    await service.start()
    assert (await source.get("sessions", row.id)).title == row.title
    async with source.connection.execute("PRAGMA user_version") as cursor:
        assert (await cursor.fetchone())[0] == 2
    dataset, _, comparison = await prepared(service)
    await service.generate(
        comparison.id, factory([AgentResponse(content="a"), AgentResponse(content="b")])
    )
    await service.label(
        comparison.id, outcome="preferred", chosen_candidate_id=comparison.display_order[0]
    )
    await service.aclose()
    reopened = SQLiteRepository(path)
    restored = PreferenceService(SQLitePreferenceRepository(reopened), sources=reopened)
    await restored.start()
    assert (await restored.summary(dataset.id))["counts"]["preferred"] == 1
    assert (
        await restored.required("preference_comparisons", comparison.id)
    ).display_order == comparison.display_order
    await restored.aclose()


async def test_concurrent_label_updates_use_revision_guard(services):
    _, service = services
    dataset, _, comparison = await prepared(service)
    await service.generate(
        comparison.id, factory([AgentResponse(content="one"), AgentResponse(content="two")])
    )
    outcomes = await asyncio.gather(
        service.label(
            comparison.id, outcome="preferred", chosen_candidate_id=comparison.display_order[0]
        ),
        service.label(comparison.id, outcome="tie"),
        return_exceptions=True,
    )
    assert sum(isinstance(x, SessionBusy) for x in outcomes) == 1
    rows = await service.repository.list("preference_labels", parent_id=comparison.id)
    assert len(rows) == 1 and rows[0].revision == 1
    assert (await service.summary(dataset.id))["counts"]["comparisons"] == 1


async def test_same_model_requests_credentials_are_isolated_and_not_persisted(services):
    _, service = services
    dataset, example, _ = await prepared(service)
    first = MODEL.model_copy(update={"api_key": SecretStr("first-private-api-value")})
    second = MODEL.model_copy(update={"api_key": SecretStr("second-private-api-value")})
    comparison = await service.create_comparison(example.id, first, second)
    requests = []
    await service.generate(
        comparison.id,
        factory([AgentResponse(content="one"), AgentResponse(content="two")], requests),
    )
    assert len(requests) == 2
    assert requests[0]["config"].model.api_key.get_secret_value() == "first-private-api-value"
    assert requests[1]["config"].model.api_key.get_secret_value() == "second-private-api-value"
    await service.label(
        comparison.id, outcome="preferred", chosen_candidate_id=comparison.display_order[0]
    )
    output = (await export_dataset(service, dataset.id))["jsonl"]
    assert "first-private-api-value" not in output and "second-private-api-value" not in output


async def test_input_mutation_is_detected_and_next_candidate_has_a_fresh_copy(services):
    _, service = services
    definition = ToolDefinition(name="tool", description="Schema only")
    _, example, comparison = await prepared(service, tools=(definition,))
    requests = []

    @asynccontextmanager
    async def lease(agent_id, model):
        class Backend(MockBackend):
            async def run(self, **kwargs):
                requests.append(kwargs)
                if len(requests) == 1:
                    kwargs["tools"][0].input_schema["changed"] = True
                else:
                    assert "changed" not in kwargs["tools"][0].input_schema
                return AgentResponse(content="observed output")

        yield Backend()

    await service.generate(comparison.id, lease)
    assert (
        await service.required("preference_candidates", comparison.candidate_ids[0])
    ).status == "failed"
    assert (
        await service.required("preference_candidates", comparison.candidate_ids[1])
    ).status == "completed"
    assert "changed" not in example.tools[0].input_schema


async def test_source_restrictions_missing_and_metadata(services):
    sessions, service = services
    pytest.importorskip("langgraph")
    from yourmeow.runtime.graph import LangGraphRuntime

    dataset = await service.create_dataset("Source restrictions")
    agent = YourMeow(
        config=AgentConfig(name="Generic", model=MODEL),
        backend=MockBackend(),
        runtime=LangGraphRuntime(),
    )
    for mode in ("metadata", "full"):
        policy = RecordingPolicy(mode=mode, patterns=("sensitive",))
        handle = await sessions.create("generic", "Generic", policy=policy)
        result = await sessions.execution(handle, agent, "sensitive").run()
        invocation = (await service.sources.list("model_invocations", parent_id=result.run_id))[0]
        with pytest.raises(ValueError, match="unredacted"):
            await service.create_from_invocation(dataset.id, invocation.id)
    with pytest.raises(ValueError, match="not found"):
        await service.create_from_invocation(dataset.id, "missing")


async def test_skipped_neither_unlabeled_empty_and_invalid_identity(services):
    _, service = services
    dataset, example, comparison = await prepared(service)
    assert (await export_dataset(service, dataset.id))["statistics"]["exclusion_reasons"] == {
        "unlabeled": 1
    }
    await service.generate(
        comparison.id, factory([AgentResponse(content="one"), AgentResponse(content="two")])
    )
    with pytest.raises(ValueError, match="actual candidate"):
        await service.label(comparison.id, outcome="preferred", chosen_candidate_id="unknown")
    await service.label(comparison.id, outcome="neither")
    assert (await export_dataset(service, dataset.id))["statistics"]["exclusion_reasons"] == {
        "neither": 1
    }
    await service.label(comparison.id, outcome="skip", expected_revision=1)
    assert (await export_dataset(service, dataset.id))["statistics"]["exclusion_reasons"] == {
        "skip": 1
    }
    empty = await service.create_comparison(example.id, MODEL, MODEL)
    await service.generate(
        empty.id, factory([AgentResponse(content=""), AgentResponse(content="actual response")])
    )
    await service.label(empty.id, outcome="preferred", chosen_candidate_id=empty.candidate_ids[1])
    assert (await export_dataset(service, dataset.id))["statistics"]["exclusion_reasons"] == {
        "empty_output": 1,
        "skip": 1,
    }


async def test_timeout_and_immediate_cancel_are_bounded(services):
    _, service = services
    _, example, _ = await prepared(service)
    comparison = await service.create_comparison(
        example.id, MODEL.model_copy(update={"request_timeout": 0.01}), MODEL
    )
    await service.generate(comparison.id, factory(["wait", AgentResponse(content="retained")]))
    assert (
        await service.required("preference_candidates", comparison.candidate_ids[0])
    ).error == "TimeoutError"
    pending = await service.create_comparison(example.id, MODEL, MODEL)
    task = service.start_generation(pending.id, factory(["wait", "wait"]))
    await service.cancel(pending.id)
    assert task.cancelled()
    assert (await service.required("preference_comparisons", pending.id)).status == "cancelled"


async def test_call_id_only_differences_are_not_exported_as_preferences(services):
    _, service = services
    dataset, _, comparison = await prepared(service)
    responses = [
        AgentResponse(
            content="",
            tool_calls=(ToolCallRequest(id=identifier, name="proposal", arguments={"value": 1}),),
        )
        for identifier in ("generated-1", "generated-2")
    ]
    await service.generate(comparison.id, factory(responses))
    await service.label(
        comparison.id, outcome="preferred", chosen_candidate_id=comparison.display_order[0]
    )
    result = await export_dataset(service, dataset.id)
    assert result["statistics"]["exclusion_reasons"] == {"identical_outputs": 1}


async def test_writer_lease_and_migration_rollback(tmp_path, monkeypatch):
    pytest.importorskip("aiosqlite")
    from yourmeow.preferences import schema
    from yourmeow.preferences.sqlite import SQLitePreferenceRepository
    from yourmeow.sessions.sqlite import SCHEMA, SQLiteRepository

    path = tmp_path / "rollback.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(SCHEMA)
    connection.close()
    original = schema.PREFERENCE_SCHEMA
    monkeypatch.setattr(
        schema, "PREFERENCE_SCHEMA", original + "\nCREATE TABLE sessions (bad INTEGER);"
    )
    with pytest.raises(StorageError):
        await SQLiteRepository(path).open()
    connection = sqlite3.connect(path)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
    assert (
        connection.execute(
            "SELECT count(*) FROM sqlite_master WHERE name='preference_datasets'"
        ).fetchone()[0]
        == 0
    )
    connection.close()
    monkeypatch.setattr(schema, "PREFERENCE_SCHEMA", original)
    first = PreferenceService(SQLitePreferenceRepository(SQLiteRepository(path)))
    second = PreferenceService(SQLitePreferenceRepository(SQLiteRepository(path)))
    await first.start()
    with pytest.raises(SessionBusy):
        await second.start()
    await first.aclose()


async def test_migration_preserves_actual_m4_recorded_protocol_fixture(tmp_path):
    pytest.importorskip("aiosqlite")
    from pathlib import Path

    from yourmeow.preferences.sqlite import SQLitePreferenceRepository
    from yourmeow.sessions.sqlite import SCHEMA, SQLiteRepository

    data = json.loads((Path(__file__).parents[1] / "docs/examples/m4-session.json").read_text())
    path = tmp_path / "actual-m4.sqlite3"
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    session = data["session"]
    db.execute(
        "INSERT INTO sessions VALUES (?,?,?,?)",
        (session["id"], session["agent_id"], session["updated_at"], json.dumps(session)),
    )
    for turn in data["turns"]:
        db.execute(
            "INSERT INTO turns VALUES (?,?,?,?,?,?)",
            (
                turn["id"],
                turn["session_id"],
                turn["task_id"],
                turn["sequence"],
                turn["status"],
                json.dumps(turn),
            ),
        )
    for bundle in data["runs"]:
        run = bundle["run"]
        db.execute(
            "INSERT INTO runs VALUES (?,?,?,?,?)",
            (run["id"], run["session_id"], run["turn_id"], run["status"], json.dumps(run)),
        )
        for invocation in bundle["model_invocations"]:
            db.execute(
                "INSERT INTO model_invocations VALUES (?,?,?,?)",
                (
                    invocation["id"],
                    invocation["run_id"],
                    invocation["sequence"],
                    json.dumps(invocation),
                ),
            )
        for tool in bundle["tool_executions"]:
            db.execute(
                "INSERT INTO tool_executions VALUES (?,?,?,?)",
                (tool["id"], tool["run_id"], tool["invocation_id"], json.dumps(tool)),
            )
        for event in bundle["runtime_events"]:
            db.execute(
                "INSERT INTO runtime_events VALUES (?,?,?,?)",
                (event["id"], event["run_id"], event["sequence"], json.dumps(event)),
            )
    for index, message in enumerate(data["messages"]):
        db.execute(
            "INSERT INTO messages VALUES (?,?,?,?)",
            (session["id"], index, None, json.dumps(message)),
        )
    tables = [
        "sessions",
        "tasks",
        "turns",
        "runs",
        "messages",
        "model_invocations",
        "tool_executions",
        "runtime_events",
    ]
    before = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables}
    db.commit()
    db.close()
    source = SQLiteRepository(path)
    service = PreferenceService(SQLitePreferenceRepository(source), sources=source)
    await service.start()
    async with source.lock:
        for table in tables:
            async with source.connection.execute(f"SELECT COUNT(*) FROM {table}") as cursor:
                assert (await cursor.fetchone())[0] == before[table]
    dataset = await service.create_dataset("Synthetic migrated M4 fixture", synthetic=True)
    invocation = data["runs"][0]["model_invocations"][0]
    example = await service.create_from_invocation(dataset.id, invocation["id"])
    assert [m.model_dump(mode="json") for m in example.messages] == invocation["messages"]
    assert [m.model_dump(mode="json") for m in await source.history(session["id"])] == data[
        "messages"
    ]
    await source.delete(session["id"])
    assert await service.repository.get("preference_examples", example.id) is None
    await service.aclose()


def test_preferences_import_without_runtime_sdk_or_web_packages():
    import subprocess
    import sys

    code = """
import importlib.abc,sys,asyncio
class Deny(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname.split('.')[0] in {'langgraph','litellm','fastapi','jsonschema','aiosqlite'}:
            raise ModuleNotFoundError(fullname)
sys.meta_path.insert(0,Deny())
from yourmeow.preferences import PreferenceService,MemoryPreferenceRepository
from yourmeow.preferences.export import export_dataset
async def main():
    service=PreferenceService(MemoryPreferenceRepository())
    dataset=await service.create_dataset('No inference dependencies')
    assert (await export_dataset(service,dataset.id))['statistics']['total_examples']==0
    await service.aclose()
asyncio.run(main())
print('preference dependency isolation passed')
"""
    result = subprocess.run(
        [sys.executable, "-c", code], text=True, capture_output=True, check=True
    )
    assert result.stdout.strip() == "preference dependency isolation passed"


async def test_context_order_and_historical_candidates_are_immutable(services):
    _, service = services
    _, example, comparison = await prepared(service)
    with pytest.raises(StorageError, match="contexts are immutable"):
        await service.repository.save(
            example.model_copy(update={"messages": (Message(role="user", content="different"),)})
        )
    with pytest.raises(StorageError, match="display order"):
        await service.repository.save(
            comparison.model_copy(
                update={"display_order": tuple(reversed(comparison.display_order))}
            )
        )
    await service.generate(
        comparison.id, factory([AgentResponse(content="a"), AgentResponse(content="b")])
    )
    candidate = await service.required("preference_candidates", comparison.candidate_ids[0])
    with pytest.raises(StorageError, match="Historical candidates"):
        await service.repository.save(
            candidate.model_copy(update={"response": AgentResponse(content="overwritten")})
        )


async def test_generic_programmatic_example_without_studio(tmp_path):
    pytest.importorskip("aiosqlite")
    import subprocess
    import sys
    from pathlib import Path

    from yourmeow.sessions.models import ModelInvocation, Run, Session, Turn, now
    from yourmeow.sessions.sqlite import SQLiteRepository

    path = tmp_path / "programmatic.sqlite3"
    repository = SQLiteRepository(path)
    await repository.open()
    session = Session(
        agent_id="generic",
        agent_name="Generic",
        recording_mode="full",
        policy={"mode": "full"},
        restorable=True,
    )
    turn = Turn(session_id=session.id, run_id="fixture-run", sequence=1, status="completed")
    run = Run(
        id=turn.run_id,
        session_id=session.id,
        turn_id=turn.id,
        agent_id="generic",
        agent_version="1",
        model_config_snapshot=MODEL.model_dump(mode="json"),
        prompt_fingerprint="fixture",
        status="completed",
        recording_status="complete",
    )
    await repository.begin(session, turn, run)
    invocation = ModelInvocation(
        run_id=run.id,
        sequence=1,
        provider="mock",
        requested_model="fixture",
        status="completed",
        messages=(
            Message(role="system", content="Generic fixture"),
            Message(role="user", content="Question"),
        ),
        tool_definitions=(),
        response=AgentResponse(content="Original fixture"),
        finished_at=now(),
    )
    await repository.save(invocation)
    await repository.aclose()
    root = Path(__file__).parents[1]
    result = await asyncio.to_thread(
        subprocess.run,
        [
            sys.executable,
            "-m",
            "examples.preferences",
            "--session-db",
            str(path),
            "--invocation-id",
            invocation.id,
            "--mock",
            "--selection",
            "A",
            "--include-synthetic",
            "--output",
            str(tmp_path / "exports"),
        ],
        cwd=root,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "Synthetic verification: True" in result.stdout
    assert len(list((tmp_path / "exports").glob("*.jsonl"))) == 2
    for file in (tmp_path / "exports").glob("*.jsonl"):
        assert len(file.read_text().splitlines()) == 1

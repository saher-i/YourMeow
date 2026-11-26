"""Versioned exports and read-only historical replay. No model/tool dependencies."""

from collections.abc import AsyncIterator

from .models import RecordedEvent
from .policy import canonical
from .repository import SessionRepository, StorageError


async def all_records(repository: SessionRepository, table: str, parent_id: str) -> list:
    rows, offset = [], 0
    while batch := await repository.list(table, parent_id=parent_id, limit=1000, offset=offset):
        rows.extend(batch)
        offset += len(batch)
    return rows


async def export_run(repository: SessionRepository, run_id: str) -> dict:
    run = await repository.get("runs", run_id)
    if run is None:
        raise StorageError("Unknown recorded run")
    session = await repository.get("sessions", run.session_id)
    return {
        "schema_version": "1.0",
        "kind": "run",
        "recording_mode": session.recording_mode,
        "completeness": {
            "restorable": session.restorable,
            "redacted": session.content_redacted,
            "recording_status": run.recording_status,
        },
        "run": run.model_dump(mode="json"),
        **{
            table: [r.model_dump(mode="json") for r in await all_records(repository, table, run.id)]
            for table in ("model_invocations", "tool_executions", "runtime_events")
        },
    }


async def export_session(repository: SessionRepository, session_id: str) -> dict:
    session = await repository.get("sessions", session_id)
    if session is None:
        raise StorageError("Unknown recorded session")
    return {
        "schema_version": "1.0",
        "kind": "session",
        "session": session.model_dump(mode="json"),
        "completeness": {"restorable": session.restorable, "redacted": session.content_redacted},
        "tasks": [
            r.model_dump(mode="json") for r in await all_records(repository, "tasks", session_id)
        ],
        "turns": [
            r.model_dump(mode="json") for r in await all_records(repository, "turns", session_id)
        ],
        "messages": [m.model_dump(mode="json") for m in await repository.history(session_id)],
        "runs": [
            await export_run(repository, r.id)
            for r in await all_records(repository, "runs", session_id)
        ],
    }


def json_export(data: dict) -> str:
    return canonical(data) + "\n"


def invocation_jsonl(data: dict) -> str:
    runs = data["runs"] if data["kind"] == "session" else [data]
    records = []
    for item in runs:
        run = item["run"]
        for invocation in item["model_invocations"]:
            records.append(
                canonical(
                    {
                        "schema_version": "1.0",
                        "kind": "model_invocation",
                        "session_id": run["session_id"],
                        "turn_id": run["turn_id"],
                        "run_id": run["id"],
                        "agent_id": run["agent_id"],
                        "model": run["model_config_snapshot"],
                        "provenance": {
                            "agent_version": run["agent_version"],
                            "prompt_fingerprint": run["prompt_fingerprint"],
                            "tool_fingerprints": run["tool_fingerprints"],
                            "runtime_config": run["runtime_config"],
                        },
                        "recording_mode": item["recording_mode"],
                        "completeness": item["completeness"],
                        "invocation": invocation,
                    }
                )
            )
    return "\n".join(records) + ("\n" if records else "")


async def replay(repository: SessionRepository, run_id: str) -> AsyncIterator[RecordedEvent]:
    """Historical event iterator only. It never invokes a model or registered callable."""
    if await repository.get("runs", run_id) is None:
        raise StorageError("Unknown recorded run")
    for event in await all_records(repository, "runtime_events", run_id):
        yield event.model_copy(deep=True)

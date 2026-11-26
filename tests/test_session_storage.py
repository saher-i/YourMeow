"""Storage/inspection work without model, runtime, or web dependencies."""

import json
import subprocess
import sys
from uuid import uuid4

import pytest

from yourmeow import Message
from yourmeow.sessions import MemoryRepository, RecordingPolicy, SessionService
from yourmeow.sessions.export import export_session
from yourmeow.sessions.models import Run, Session, Turn
from yourmeow.sessions.policy import fingerprint


async def test_memory_record_inspection_without_optional_imports():
    repository = MemoryRepository()
    service = SessionService(repository)
    handle = await service.create("generic", "Generic", policy=RecordingPolicy(mode="full"))
    turn = Turn(session_id=handle.session.id, run_id=str(uuid4()), sequence=1)
    run = Run(
        id=turn.run_id,
        session_id=handle.session.id,
        turn_id=turn.id,
        agent_id="generic",
        agent_version="1",
        prompt_fingerprint=fingerprint("system"),
    )
    await repository.begin(handle.session, turn, run)
    run.status = "completed"
    turn.status = "completed"
    await repository.save(
        turn, run, history=(handle.session.id, [Message(role="user", content="retained")])
    )
    data = await export_session(repository, handle.session.id)
    assert data["messages"][0]["content"] == "retained"
    await service.aclose()


def test_session_imports_are_independent():
    script = """
import importlib.abc,sys
class Deny(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname.split('.')[0] in {'langgraph','litellm','fastapi','aiosqlite'}:
            raise ModuleNotFoundError(fullname)
sys.meta_path.insert(0,Deny())
from yourmeow.sessions import MemoryRepository,SessionService,RecordingPolicy
from yourmeow.sessions.export import replay,export_session
from yourmeow import MockBackend
try:
    from yourmeow.sessions.sqlite import SQLiteRepository
except ImportError as exc:
    assert 'yourmeow[sessions]' in str(exc)
else:
    raise AssertionError('Expected optional installation message')
print('isolated imports passed')
"""
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "isolated imports passed"


async def test_sqlite_contract_without_runtime(tmp_path):
    pytest.importorskip("aiosqlite")
    from yourmeow.sessions.sqlite import SQLiteRepository

    repository = SQLiteRepository(tmp_path / "isolated.sqlite3")
    service = SessionService(repository)
    # Concurrent first creates exercise synchronized service initialization.
    import asyncio

    a, b = await asyncio.gather(
        service.create("one", "One", policy=RecordingPolicy(mode="metadata")),
        service.create("two", "Two", policy=RecordingPolicy(mode="metadata")),
    )
    assert a.session.id != b.session.id
    assert len(await repository.list("sessions")) == 2
    await service.aclose()
    reopened = SQLiteRepository(tmp_path / "isolated.sqlite3")
    await reopened.open()
    assert isinstance(await reopened.get("sessions", a.session.id), Session)
    assert (
        json.loads((await reopened.get("sessions", b.session.id)).model_dump_json())[
            "schema_version"
        ]
        == "1.0"
    )
    await reopened.aclose()


async def test_initialization_failure_and_serialization_are_sanitized(tmp_path):
    from yourmeow.sessions import StorageError

    repository = MemoryRepository()
    with pytest.raises(StorageError, match="serialize"):
        await repository.save(Session(agent_id="x", agent_name="X", metadata={"bad": object()}))
    assert await repository.list("sessions") == []
    pytest.importorskip("aiosqlite")
    from yourmeow.sessions.sqlite import SQLiteRepository

    parent = tmp_path / "file-not-directory"
    parent.write_text("blocking file")
    with pytest.raises(StorageError, match="initialize"):
        await SQLiteRepository(parent / "db.sqlite3").open()

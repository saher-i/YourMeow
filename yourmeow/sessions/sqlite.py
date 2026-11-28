"""Async SQLite records, atomic batches, and an exclusive local execution-service lease."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

try:
    import aiosqlite
except ImportError:
    raise ImportError('Install session persistence: pip install "yourmeow[sessions]"') from None

from ..core.models import Message
from .memory import table_for
from .models import RECORD_TYPES, Record, Run, Session, Turn, now
from .policy import canonical
from .repository import SessionBusy, StorageError

SCHEMA = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, updated_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE INDEX sessions_agent ON sessions(agent_id, updated_at);
CREATE TABLE tasks (id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, payload TEXT NOT NULL);
CREATE TABLE turns (id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, task_id TEXT REFERENCES tasks(id), sequence INTEGER NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(session_id,sequence));
CREATE TABLE runs (id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, turn_id TEXT NOT NULL UNIQUE REFERENCES turns(id) ON DELETE CASCADE, status TEXT NOT NULL, payload TEXT NOT NULL);
CREATE UNIQUE INDEX one_active_run ON runs(session_id) WHERE status='running';
CREATE TABLE messages (session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, sequence INTEGER NOT NULL, turn_id TEXT REFERENCES turns(id) ON DELETE CASCADE, payload TEXT NOT NULL, PRIMARY KEY(session_id,sequence));
CREATE TABLE model_invocations (id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, sequence INTEGER NOT NULL, payload TEXT NOT NULL, UNIQUE(run_id,sequence));
CREATE TABLE tool_executions (id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, invocation_id TEXT NOT NULL REFERENCES model_invocations(id) ON DELETE CASCADE, payload TEXT NOT NULL);
CREATE TABLE runtime_events (id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, sequence INTEGER NOT NULL, payload TEXT NOT NULL, UNIQUE(run_id,sequence));
CREATE INDEX turns_session ON turns(session_id);
CREATE INDEX runs_session ON runs(session_id);
CREATE INDEX tools_run ON tool_executions(run_id);
PRAGMA user_version=1;
"""


class SQLiteRepository:
    persistent = True

    def __init__(
        self, path: str | Path = "~/.yourmeow/sessions.sqlite3", *, busy_timeout_ms: int = 5000
    ) -> None:
        self.path = Path(path).expanduser()
        self.busy_timeout_ms = max(0, int(busy_timeout_ms))
        self.connection = None
        self.lock = asyncio.Lock()
        self._lease = None

    async def open(self) -> None:
        async with self.lock:
            if self.connection is not None:
                return
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                self.connection = await aiosqlite.connect(self.path, isolation_level=None)
                if os.name == "posix":
                    self.path.chmod(0o600)
                await self.connection.execute("PRAGMA foreign_keys=ON")
                await self.connection.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
                await self.connection.execute("PRAGMA journal_mode=WAL")
                async with self.connection.execute("PRAGMA user_version") as cursor:
                    version = (await cursor.fetchone())[0]
                if version not in (0, 1, 2):
                    raise StorageError("Unsupported session database schema version")
                if version < 2:
                    # Migrations obey the same cross-process writer policy as execution.
                    await self.acquire_writer()
                    try:
                        from ..preferences.schema import PREFERENCE_SCHEMA

                        script = (SCHEMA if version == 0 else "") + PREFERENCE_SCHEMA
                        await self.connection.executescript(
                            "BEGIN IMMEDIATE;\n" + script + "\nCOMMIT;"
                        )
                    finally:
                        if self._lease is not None:
                            self._lease.close()
                            self._lease = None

            except BaseException as exc:
                if self.connection is not None:
                    await self.connection.close()
                    self.connection = None
                if isinstance(exc, (asyncio.CancelledError, StorageError)):
                    raise
                raise StorageError("Cannot initialize session database") from None

    async def acquire_writer(self) -> None:
        if self._lease is not None:
            raise SessionBusy("Recording service already started")
        lease = None
        try:
            lease = await asyncio.to_thread(open, str(self.path) + ".lock", "a+b")
            if os.name == "posix":
                import fcntl

                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                import msvcrt

                lease.write(b"0")
                lease.seek(0)
                msvcrt.locking(lease.fileno(), msvcrt.LK_NBLCK, 1)
            self._lease = lease
        except OSError:
            if lease:
                lease.close()
            raise SessionBusy(
                "Another recording service owns this database; inspection is still available"
            ) from None

    async def aclose(self) -> None:
        async with self.lock:
            if self.connection is not None:
                await self.connection.close()
                self.connection = None
            if self._lease is not None:
                self._lease.close()
                self._lease = None

    @asynccontextmanager
    async def transaction(self):
        await self.open()
        async with self.lock:
            try:
                await self.connection.execute("BEGIN IMMEDIATE")
                yield
                await self.connection.commit()
            except BaseException as exc:
                await asyncio.shield(self.connection.rollback())
                if isinstance(exc, (asyncio.CancelledError, StorageError)):
                    raise
                raise StorageError("Session storage transaction failed") from None

    def _columns(self, record: Record) -> dict:
        table = table_for(record)
        columns = {"id": record.id}
        names = {
            "sessions": ("agent_id", "updated_at"),
            "tasks": ("session_id",),
            "turns": ("session_id", "task_id", "sequence", "status"),
            "runs": ("session_id", "turn_id", "status"),
            "model_invocations": ("run_id", "sequence"),
            "tool_executions": ("run_id", "invocation_id"),
            "runtime_events": ("run_id", "sequence"),
        }[table]
        data = record.model_dump(mode="json")
        columns.update({key: data[key] for key in names})
        columns["payload"] = canonical(data)
        return columns

    async def _save(self, records: tuple[Record, ...]) -> None:
        for record in records:
            table = table_for(record)
            if table in ("runs", "turns"):
                async with self.connection.execute(
                    f"SELECT status FROM {table} WHERE id=?", (record.id,)
                ) as cursor:
                    previous = await cursor.fetchone()
                if previous and previous[0] != "running" and previous[0] != record.status:
                    raise StorageError("Terminal execution cannot transition")
            columns = self._columns(record)
            keys = list(columns)
            sql = (
                f"INSERT INTO {table} ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)}) ON CONFLICT(id) DO UPDATE SET "
                + ",".join(f"{key}=excluded.{key}" for key in keys if key != "id")
            )
            await self.connection.execute(sql, tuple(columns.values()))

    async def save(
        self, *records: Record, history: tuple[str, list[Message]] | None = None
    ) -> None:
        async with self.transaction():
            await self._save(records)
            if history is not None:
                session_id, messages = history
                async with self.connection.execute(
                    "SELECT sequence,payload,turn_id FROM messages WHERE session_id=? ORDER BY sequence",
                    (session_id,),
                ) as cursor:
                    old = {row[0]: row for row in await cursor.fetchall()}
                turn_id = next((r.turn_id for r in records if isinstance(r, Run)), None)
                await self.connection.execute(
                    "DELETE FROM messages WHERE session_id=?", (session_id,)
                )
                for sequence, message in enumerate(messages):
                    payload = message.model_dump_json()
                    origin = (
                        old[sequence][2]
                        if sequence in old and old[sequence][1] == payload
                        else turn_id
                    )
                    await self.connection.execute(
                        "INSERT INTO messages VALUES (?,?,?,?)",
                        (session_id, sequence, origin, payload),
                    )

    async def get(self, table: str, record_id: str) -> Record | None:
        if table not in RECORD_TYPES:
            raise ValueError("Unknown record table")
        await self.open()
        async with self.lock:
            try:
                async with self.connection.execute(
                    f"SELECT payload FROM {table} WHERE id=?", (record_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                return RECORD_TYPES[table].model_validate_json(row[0]) if row else None
            except (aiosqlite.Error, ValueError):
                raise StorageError("Cannot read session record") from None

    async def list(
        self,
        table: str,
        *,
        parent_id: str | None = None,
        agent_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Record]:
        if table not in RECORD_TYPES or not 1 <= limit <= 1000 or offset < 0:
            raise ValueError("Invalid record query")
        conditions, args = [], []
        if parent_id is not None:
            parent = "session_id" if table in ("tasks", "turns", "runs") else "run_id"
            if table == "sessions":
                raise ValueError("Sessions have no parent")
            conditions.append(f"{parent}=?")
            args.append(parent_id)
        if agent_id is not None:
            if table not in ("sessions", "runs"):
                raise ValueError("Agent filtering applies to sessions")
            if table == "runs":
                conditions.append("json_extract(payload,'$.agent_id')=?")
            else:
                conditions.append("agent_id=?")
            args.append(agent_id)
        order = (
            "updated_at DESC"
            if table == "sessions"
            else "sequence"
            if table in ("turns", "model_invocations", "runtime_events")
            else "rowid"
        )
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        await self.open()
        async with self.lock:
            try:
                async with self.connection.execute(
                    f"SELECT payload FROM {table}{where} ORDER BY {order} LIMIT ? OFFSET ?",
                    (*args, limit, offset),
                ) as cursor:
                    rows = await cursor.fetchall()
                return [RECORD_TYPES[table].model_validate_json(row[0]) for row in rows]
            except (aiosqlite.Error, ValueError):
                raise StorageError("Cannot list session records") from None

    async def begin(self, session: Session, turn: Turn, run: Run) -> None:
        async with self.transaction():
            async with self.connection.execute(
                "SELECT id FROM runs WHERE session_id=? AND status='running'", (session.id,)
            ) as cursor:
                if await cursor.fetchone():
                    raise SessionBusy("A run is already active for this session")
            if turn.task_id:
                async with self.connection.execute(
                    "SELECT session_id FROM tasks WHERE id=?", (turn.task_id,)
                ) as cursor:
                    task = await cursor.fetchone()
                if not task or task[0] != session.id:
                    raise StorageError("Task does not belong to session")
            async with self.connection.execute(
                "SELECT COALESCE(MAX(sequence),0)+1 FROM turns WHERE session_id=?", (session.id,)
            ) as cursor:
                turn.sequence = (await cursor.fetchone())[0]
            await self._save((session, turn, run))

    async def history(self, session_id: str) -> list[Message]:
        await self.open()
        async with self.lock:
            try:
                async with self.connection.execute(
                    "SELECT payload FROM messages WHERE session_id=? ORDER BY sequence",
                    (session_id,),
                ) as cursor:
                    return [Message.model_validate_json(row[0]) for row in await cursor.fetchall()]
            except (aiosqlite.Error, ValueError):
                raise StorageError("Cannot restore conversation history") from None

    async def delete(self, session_id: str) -> None:
        async with self.transaction():
            async with self.connection.execute(
                "SELECT id FROM runs WHERE session_id=? AND status='running'", (session_id,)
            ) as cursor:
                if await cursor.fetchone():
                    raise SessionBusy("Cancel the active run before deleting")
            await self.connection.execute("DELETE FROM sessions WHERE id=?", (session_id,))

    async def recover(self) -> int:
        """Call only after acquiring the process writer lease. Never reruns tools."""
        records = []
        for table in ("runs", "turns", "model_invocations", "tool_executions"):
            offset = 0
            while batch := await self.list(table, limit=1000, offset=offset):
                for record in batch:
                    if record.status == "running":
                        record.status = "interrupted"
                        if hasattr(record, "finished_at"):
                            record.finished_at = now()
                        if isinstance(record, Run):
                            record.recording_status = "partial"
                            record.error = "process_interrupted"
                            if (
                                record.planning
                                and record.planning.get("router")
                                and record.planning["router"]["status"] == "running"
                            ):
                                record.planning["router"]["status"] = "interrupted"
                            if record.planning and record.planning["status"] in (
                                "running",
                                "routing",
                            ):
                                record.planning["status"] = "interrupted"
                        records.append(record)
                offset += len(batch)
        if records:
            await self.save(*records)
        return sum(isinstance(r, Run) for r in records)

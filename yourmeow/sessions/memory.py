"""Isolated transactional repository for tests and temporary applications."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from copy import deepcopy

from ..core.models import Message
from .models import RECORD_TYPES, Record, Run, Session, Turn, now
from .policy import canonical
from .repository import SessionBusy, StorageError


def table_for(record: Record) -> str:
    return next(name for name, cls in RECORD_TYPES.items() if isinstance(record, cls))


class MemoryRepository:
    persistent = False

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Record]] = {name: {} for name in RECORD_TYPES}
        self.messages: dict[str, list[Message]] = {}
        self.lock = asyncio.Lock()
        self.writer = False
        self.delete_handlers: list[Callable[[str], None]] = []

    async def open(self) -> None:
        pass

    async def acquire_writer(self) -> None:
        if self.writer:
            raise SessionBusy("A recording service already owns this repository")
        self.writer = True

    async def aclose(self) -> None:
        self.writer = False

    async def save(
        self, *records: Record, history: tuple[str, list[Message]] | None = None
    ) -> None:
        try:
            for record in records:
                canonical(record.model_dump(mode="json"))
        except (ValueError, TypeError):
            raise StorageError("Cannot serialize session record") from None
        async with self.lock:
            rows = deepcopy(self.rows)
            for record in records:
                table = table_for(record)
                parent = getattr(record, "session_id", None)
                if parent is not None and parent not in rows["sessions"]:
                    raise StorageError("Unknown session")
                if (
                    hasattr(record, "run_id")
                    and table != "turns"
                    and record.run_id not in rows["runs"]
                ):
                    raise StorageError("Unknown run")
                previous = rows[table].get(record.id)
                if (
                    previous
                    and hasattr(previous, "status")
                    and previous.status != "running"
                    and table in ("runs", "turns")
                    and previous.status != record.status
                ):
                    raise StorageError("Terminal execution cannot transition")
                rows[table][record.id] = record.model_copy(deep=True)
            self.rows = rows
            if history is not None:
                self.messages[history[0]] = deepcopy(history[1])

    async def get(self, table: str, record_id: str) -> Record | None:
        if table not in RECORD_TYPES:
            raise ValueError("Unknown record table")
        return deepcopy(self.rows[table].get(record_id))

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
            raise ValueError("Invalid pagination")
        if parent_id is not None and table == "sessions":
            raise ValueError("Sessions have no parent")
        if agent_id is not None and table not in ("sessions", "runs"):
            raise ValueError("Agent filtering applies to sessions and runs")
        values = list(self.rows[table].values())
        if parent_id is not None:
            field = "session_id" if table in ("tasks", "turns", "runs") else "run_id"
            values = [r for r in values if getattr(r, field) == parent_id]
        if agent_id:
            values = [r for r in values if getattr(r, "agent_id", None) == agent_id]
        key = (
            (lambda r: r.updated_at)
            if table == "sessions"
            else (lambda r: getattr(r, "sequence", getattr(r, "started_at", r.id)))
        )
        values.sort(key=key, reverse=table == "sessions")
        return deepcopy(values[offset : offset + limit])

    async def begin(self, session: Session, turn: Turn, run: Run) -> None:
        async with self.lock:
            if any(
                r.session_id == session.id and r.status == "running"
                for r in self.rows["runs"].values()
            ):
                raise SessionBusy("A run is already active for this session")
            turn.sequence = 1 + max(
                (t.sequence for t in self.rows["turns"].values() if t.session_id == session.id),
                default=0,
            )
            if turn.task_id and (
                turn.task_id not in self.rows["tasks"]
                or self.rows["tasks"][turn.task_id].session_id != session.id
            ):
                raise StorageError("Task does not belong to session")
            for record in (session, turn, run):
                self.rows[table_for(record)][record.id] = record.model_copy(deep=True)

    async def history(self, session_id: str) -> list[Message]:
        return deepcopy(self.messages.get(session_id, []))

    async def delete(self, session_id: str) -> None:
        async with self.lock:
            runs = {r.id for r in self.rows["runs"].values() if r.session_id == session_id}
            if any(self.rows["runs"][r].status == "running" for r in runs):
                raise SessionBusy("Cancel the active run before deleting")
            for table, values in self.rows.items():
                self.rows[table] = {
                    k: r
                    for k, r in values.items()
                    if k != session_id
                    and getattr(r, "session_id", None) != session_id
                    and getattr(r, "run_id", None) not in runs
                }
            self.messages.pop(session_id, None)
            for handler in self.delete_handlers:
                handler(session_id)

    async def recover(self) -> int:
        records = []
        for table in ("runs", "turns", "model_invocations", "tool_executions"):
            for record in self.rows[table].values():
                if record.status == "running":
                    copy = record.model_copy(deep=True)
                    copy.status = "interrupted"
                    if hasattr(copy, "finished_at"):
                        copy.finished_at = now()
                    if isinstance(copy, Run):
                        copy.recording_status = "partial"
                        copy.error = "process_interrupted"
                        if (
                            copy.planning
                            and copy.planning.get("router")
                            and copy.planning["router"]["status"] == "running"
                        ):
                            copy.planning["router"]["status"] = "interrupted"
                        if copy.planning and copy.planning["status"] in ("running", "routing"):
                            copy.planning["status"] = "interrupted"
                    records.append(copy)
        if records:
            await self.save(*records)
        return sum(isinstance(r, Run) for r in records)

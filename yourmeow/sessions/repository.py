"""Small asynchronous storage contract. No orchestration or provider imports."""

from __future__ import annotations

from typing import Protocol

from ..core.models import Message
from .models import Record, Session


class StorageError(RuntimeError):
    """Sanitized local storage failure."""


class SessionBusy(StorageError):
    pass


class SessionRepository(Protocol):
    persistent: bool

    async def open(self) -> None: ...
    async def aclose(self) -> None: ...
    async def save(
        self, *records: Record, history: tuple[str, list[Message]] | None = None
    ) -> None: ...
    async def get(self, table: str, record_id: str) -> Record | None: ...
    async def list(
        self,
        table: str,
        *,
        parent_id: str | None = None,
        agent_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Record]: ...
    async def begin(self, session: Session, turn: Record, run: Record) -> None: ...
    async def history(self, session_id: str) -> list[Message]: ...
    async def delete(self, session_id: str) -> None: ...
    async def recover(self) -> int: ...
    async def acquire_writer(self) -> None: ...

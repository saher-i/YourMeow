"""Optional session APIs. SQLite is imported only when explicitly requested."""

from .memory import MemoryRepository
from .models import ModelInvocation, RecordedEvent, Run, Session, Task, ToolExecution, Turn
from .policy import RecordingPolicy
from .recorder import SessionRecorder
from .repository import SessionBusy, SessionRepository, StorageError
from .service import SessionHandle, SessionService

__all__ = [
    "MemoryRepository",
    "ModelInvocation",
    "RecordedEvent",
    "RecordingPolicy",
    "Run",
    "SQLiteRepository",
    "Session",
    "SessionBusy",
    "SessionHandle",
    "SessionRecorder",
    "SessionRepository",
    "SessionService",
    "StorageError",
    "Task",
    "ToolExecution",
    "Turn",
]


def __getattr__(name: str):
    if name == "SQLiteRepository":
        from .sqlite import SQLiteRepository

        return SQLiteRepository
    raise AttributeError(name)

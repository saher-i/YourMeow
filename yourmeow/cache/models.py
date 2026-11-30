"""Content cache contracts. Scores describe similarity, never correctness."""

from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class CacheRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    text: str = Field(min_length=1, max_length=16000)
    scope: str = Field(min_length=1)
    history_messages: int = Field(default=0, ge=0)
    # Separate from recording consent. False means no query text may be persisted.
    allow_verification: bool = False
    source_session_id: str | None = None


class CacheEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str = Field(default_factory=lambda: str(uuid4()))
    scope: str = Field(min_length=1)
    request: str = Field(min_length=1, max_length=16000)
    response: str = Field(min_length=1, max_length=4000)
    review_status: Literal["draft", "approved"] = "draft"
    reviewed_by: str | None = None
    provenance: str = Field(min_length=1)
    max_history_messages: int | None = Field(default=None, ge=0)
    expires_at: float | None = None
    source_session_id: str | None = None


class CacheTrace(BaseModel):
    status: Literal["hit", "miss", "shadow", "error", "ineligible"]
    source: Literal["exact", "verified_alias"] | None = None
    entry_id: str | None = None
    reviewed_by: str | None = None
    similarity: float | None = None
    duration_seconds: float = 0
    embedding_seconds: float | None = None
    index_seconds: float | None = None
    error: str | None = None


class CacheLookup(BaseModel):
    response: str | None = None
    trace: CacheTrace


class VerificationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reusable: bool
    reason: str = Field(min_length=1, max_length=500)

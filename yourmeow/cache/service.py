"""Exact reviewed serving, semantic shadow lookup, explicitly drained JudgeCat queue."""

import asyncio
from collections import deque
from time import monotonic
from typing import Protocol

from .models import CacheEntry, CacheLookup, CacheRequest, CacheTrace, VerificationDecision
from .store import CacheStore


class Embedder(Protocol):
    async def embed(self, text: str) -> list[float]: ...


class VectorIndex(Protocol):
    async def upsert(self, entry_id: str, scope: str, vector: list[float]) -> None: ...
    async def search(self, scope: str, vector: list[float]) -> list[tuple[str, float]]: ...


class Verifier(Protocol):
    name: str

    async def verify(self, request: CacheRequest, entry: CacheEntry) -> VerificationDecision: ...


class CacheCat:
    """Caller owns lifecycle. No background inference starts automatically.

    Semantic candidates never directly answer a request. A configured JudgeCat can
    review consented candidates during an explicit idle drain, approving exact
    paraphrases for future requests only. This is an experimental quality gate,
    not proof of semantic equivalence.
    """

    def __init__(
        self,
        store: CacheStore,
        *,
        embedder: Embedder | None = None,
        index: VectorIndex | None = None,
        verifier: Verifier | None = None,
        min_similarity: float = 0.9,
        max_pending: int = 32,
        lookup_timeout_seconds: float = 0.25,
    ):
        if (embedder is None) != (index is None):
            raise ValueError("Semantic lookup requires both an embedder and an index")
        if not 0 <= min_similarity <= 1 or max_pending < 1 or lookup_timeout_seconds <= 0:
            raise ValueError("Invalid cache configuration")
        self.store, self.embedder, self.index, self.verifier = store, embedder, index, verifier
        self.min_similarity = min_similarity
        self.lookup_timeout_seconds = lookup_timeout_seconds
        self.pending = deque(maxlen=max_pending)
        self._draining = asyncio.Lock()

    async def seed(self, entries: list[CacheEntry]):
        for entry in entries:
            await self.store.put(entry)

    async def reindex(self):
        """Explicit maintenance; never embed an entire seed set on the request path."""
        if self.embedder is None or self.index is None:
            raise ValueError("Semantic lookup is not configured")
        for entry in await self.store.entries():
            if entry.review_status == "approved":
                await self.index.upsert(
                    entry.id, entry.scope, await self.embedder.embed(entry.request)
                )

    async def lookup(self, request: CacheRequest) -> CacheLookup:
        started = monotonic()
        trace = CacheTrace(status="miss")
        try:
            async with asyncio.timeout(self.lookup_timeout_seconds):
                found = await self.store.lookup(request)
                if found:
                    entry, source, reviewer = found
                    trace.status, trace.source = "hit", source
                    trace.entry_id, trace.reviewed_by = entry.id, reviewer
                    return CacheLookup(response=entry.response, trace=trace)
                if self.embedder is None:
                    return CacheLookup(trace=trace)
                stage = monotonic()
                vector = await self.embedder.embed(request.text)
                trace.embedding_seconds = monotonic() - stage
                stage = monotonic()
                candidates = await self.index.search(request.scope, vector)
                trace.index_seconds = monotonic() - stage
                for entry_id, score in candidates:
                    entry = await self.store.get(entry_id)
                    if (
                        entry
                        and self.store.eligible(entry, request)
                        and score >= self.min_similarity
                    ):
                        trace.status, trace.entry_id, trace.similarity = "shadow", entry_id, score
                        if request.allow_verification and self.verifier:
                            # Bounded and in-memory: query texts are not automatically persisted.
                            item = (request, entry)
                            if item not in self.pending:
                                self.pending.append(item)
                        break
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - cache failure must not break execution
            trace.status, trace.error = "error", type(exc).__name__
        finally:
            trace.duration_seconds = monotonic() - started
        return CacheLookup(trace=trace)

    async def delete_source(self, session_id: str):
        self.pending = deque(
            (
                (req, entry)
                for req, entry in self.pending
                if req.source_session_id != session_id and entry.source_session_id != session_id
            ),
            maxlen=self.pending.maxlen,
        )
        await self.store.delete_source(session_id)

    async def review_pending(self, *, timeout_seconds: float = 30) -> list[dict]:
        """Call off-path while local inference is idle. No retries or domain tools.

        Promotions require separate write consent on the request. Failures drop
        that candidate and return sanitized audit outcomes, never raw exceptions.
        """
        if self.verifier is None:
            return []
        outcomes = []
        async with self._draining:
            while self.pending:
                request, entry = self.pending.popleft()
                try:
                    async with asyncio.timeout(timeout_seconds):
                        decision = await self.verifier.verify(request, entry)
                    promoted = decision.reusable and await self.store.promote(
                        request, entry, self.verifier.name
                    )
                    outcomes.append(
                        {
                            "entry_id": entry.id,
                            "promoted": bool(promoted),
                            "reason": decision.reason,
                        }
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    outcomes.append(
                        {"entry_id": entry.id, "promoted": False, "error": type(exc).__name__}
                    )
        return outcomes

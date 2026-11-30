"""SQLite is authoritative; vector candidates are always rechecked here."""

import asyncio
import json
import sqlite3
from pathlib import Path
from time import time

from .models import CacheEntry, CacheRequest


def exact_key(text: str) -> str:
    # Only Unicode normalization and surrounding whitespace; no intent parsing.
    import unicodedata

    return unicodedata.normalize("NFC", text).strip()


class CacheStore:
    """Application-owned persistent store; no automatic recording ingestion."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.lock = asyncio.Lock()
        self.ready = False

    async def _transaction(self, operation):
        async with self.lock:

            def execute():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with sqlite3.connect(self.path) as db:
                    db.execute("PRAGMA foreign_keys=ON")
                    if not self.ready:
                        db.executescript("""
                            CREATE TABLE IF NOT EXISTS cache_deleted_sources (id TEXT PRIMARY KEY);
                            CREATE TABLE IF NOT EXISTS cache_entries (
                                id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                            CREATE TABLE IF NOT EXISTS cache_aliases (
                                scope TEXT NOT NULL, request TEXT NOT NULL,
                                entry_id TEXT NOT NULL REFERENCES cache_entries(id) ON DELETE CASCADE,
                                reviewer TEXT NOT NULL, source_session_id TEXT,
                                PRIMARY KEY(scope, request, entry_id));
                        """)
                    return operation(db)

            result = await asyncio.to_thread(execute)
            self.ready = True
            return result

    async def put(self, entry: CacheEntry):
        if entry.review_status == "approved" and not entry.reviewed_by:
            raise ValueError("Approved entries require explicit review provenance")

        def write(db):
            if (
                entry.source_session_id
                and db.execute(
                    "SELECT 1 FROM cache_deleted_sources WHERE id=?", (entry.source_session_id,)
                ).fetchone()
            ):
                raise ValueError("Cannot cache data from a deleted source")
            # Updating an entry invalidates all previously reviewed paraphrases.
            old = db.execute("SELECT payload FROM cache_entries WHERE id=?", (entry.id,)).fetchone()
            if old and old[0] != entry.model_dump_json():
                db.execute("DELETE FROM cache_aliases WHERE entry_id=?", (entry.id,))
            db.execute(
                "INSERT INTO cache_entries VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                (entry.id, entry.model_dump_json()),
            )

        await self._transaction(write)

    @staticmethod
    def eligible(entry: CacheEntry, request: CacheRequest) -> bool:
        return (
            entry.review_status == "approved"
            and bool(entry.reviewed_by)
            and entry.scope == request.scope
            and (entry.expires_at is None or entry.expires_at > time())
            and (
                entry.max_history_messages is None
                or request.history_messages <= entry.max_history_messages
            )
        )

    async def get(self, entry_id: str) -> CacheEntry | None:
        row = await self._transaction(
            lambda db: db.execute(
                "SELECT payload FROM cache_entries WHERE id=?", (entry_id,)
            ).fetchone()
        )
        return CacheEntry.model_validate_json(row[0]) if row else None

    async def entries(self) -> list[CacheEntry]:
        rows = await self._transaction(
            lambda db: db.execute("SELECT payload FROM cache_entries ORDER BY id").fetchall()
        )
        return [CacheEntry.model_validate_json(row[0]) for row in rows]

    async def lookup(self, request: CacheRequest):
        def find(db):
            rows = db.execute("SELECT payload FROM cache_entries ORDER BY id").fetchall()
            for row in rows:
                entry = CacheEntry.model_validate_json(row[0])
                if not self.eligible(entry, request):
                    continue
                if exact_key(entry.request) == exact_key(request.text):
                    return entry, "exact", entry.reviewed_by
                alias = db.execute(
                    "SELECT reviewer FROM cache_aliases WHERE scope=? AND request=? AND entry_id=?",
                    (request.scope, exact_key(request.text), entry.id),
                ).fetchone()
                if alias:
                    return entry, "verified_alias", alias[0]
            return None

        return await self._transaction(find)

    async def promote(self, request: CacheRequest, original: CacheEntry, reviewer: str) -> bool:
        def write(db):
            for source in (request.source_session_id, original.source_session_id):
                if (
                    source
                    and db.execute(
                        "SELECT 1 FROM cache_deleted_sources WHERE id=?", (source,)
                    ).fetchone()
                ):
                    return False
            row = db.execute(
                "SELECT payload FROM cache_entries WHERE id=?", (original.id,)
            ).fetchone()
            # An asynchronous judge must not approve an edited/revoked/deleted answer.
            if (
                not row
                or row[0] != original.model_dump_json()
                or not self.eligible(original, request)
            ):
                return False
            db.execute(
                "INSERT OR REPLACE INTO cache_aliases VALUES (?,?,?,?,?)",
                (
                    request.scope,
                    exact_key(request.text),
                    original.id,
                    reviewer,
                    request.source_session_id,
                ),
            )
            return True

        return await self._transaction(write)

    async def delete(self, entry_id: str):
        await self._transaction(
            lambda db: db.execute("DELETE FROM cache_entries WHERE id=?", (entry_id,))
        )

    async def delete_source(self, session_id: str):
        def remove(db):
            db.execute("INSERT OR IGNORE INTO cache_deleted_sources VALUES (?)", (session_id,))
            db.execute("DELETE FROM cache_aliases WHERE source_session_id=?", (session_id,))
            for row in db.execute("SELECT id,payload FROM cache_entries").fetchall():
                if json.loads(row[1]).get("source_session_id") == session_id:
                    db.execute("DELETE FROM cache_entries WHERE id=?", (row[0],))

        await self._transaction(remove)

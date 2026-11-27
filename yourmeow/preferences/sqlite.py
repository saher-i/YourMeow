"""Preference persistence on an existing M4 SQLite connection, never a second writer."""

from ..sessions.models import Record
from ..sessions.policy import canonical
from ..sessions.repository import StorageError
from ..sessions.sqlite import SQLiteRepository
from .models import PREFERENCE_TYPES, PreferenceLabel
from .repository import parent_column, revised, table_for, validate_query, validate_update


class SQLitePreferenceRepository:
    persistent = True

    def __init__(self, sessions: SQLiteRepository) -> None:
        self.sessions = sessions
        self._owns_connection = False

    async def open(self) -> None:
        await self.sessions.open()
        if self.sessions._lease is None:
            try:
                await self.sessions.acquire_writer()
                self._owns_connection = True
            except BaseException:
                await self.sessions.aclose()
                raise

    async def aclose(self) -> None:
        if self._owns_connection:
            await self.sessions.aclose()
            self._owns_connection = False

    def _writer(self) -> None:
        if self.sessions._lease is None:
            raise StorageError("Start the shared preference/session writer before modifying data")

    async def _get(self, table: str, identifier: str) -> Record | None:
        async with self.sessions.connection.execute(
            f"SELECT payload FROM {table} WHERE id=?", (identifier,)
        ) as cursor:
            row = await cursor.fetchone()
        return PREFERENCE_TYPES[table].model_validate_json(row[0]) if row else None

    async def get(self, table: str, identifier: str) -> Record | None:
        validate_query(table, 1, 0)
        await self.sessions.open()
        async with self.sessions.lock:
            return await self._get(table, identifier)

    async def list(
        self, table: str, *, parent_id: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[Record]:
        validate_query(table, limit, offset)
        where = f" WHERE {parent_column(table)}=?" if parent_id is not None else ""
        params = (parent_id, limit, offset) if parent_id is not None else (limit, offset)
        await self.sessions.open()
        async with self.sessions.lock:
            async with self.sessions.connection.execute(
                f"SELECT payload FROM {table}{where} ORDER BY rowid LIMIT ? OFFSET ?", params
            ) as cursor:
                rows = await cursor.fetchall()
            return [PREFERENCE_TYPES[table].model_validate_json(row[0]) for row in rows]

    async def _save(self, records: tuple[Record, ...]) -> None:
        for record in records:
            table = table_for(record)
            record = PREFERENCE_TYPES[table].model_validate(record.model_dump(mode="json"))
            previous = await self._get(table, record.id)
            validate_update(previous, record)
            data = record.model_dump(mode="json")
            columns = {"id": record.id}
            fields = {
                "preference_datasets": ("updated_at",),
                "preference_examples": ("dataset_id", "source_session_id", "source_invocation_id"),
                "preference_candidates": ("example_id",),
                "preference_comparisons": ("dataset_id", "example_id", "status"),
                "preference_labels": ("comparison_id", "revision"),
            }[table]
            columns.update({k: data[k] for k in fields})
            if table == "preference_comparisons":
                columns.update(
                    candidate_a_id=record.candidate_ids[0], candidate_b_id=record.candidate_ids[1]
                )
            columns["payload"] = canonical(data)
            names = list(columns)
            await self.sessions.connection.execute(
                f"INSERT INTO {table} ({','.join(names)}) VALUES ({','.join('?' for _ in names)}) ON CONFLICT(id) DO UPDATE SET "
                + ",".join(f"{k}=excluded.{k}" for k in names if k != "id"),
                tuple(columns.values()),
            )

    async def save(self, *records: Record) -> None:
        self._writer()
        async with self.sessions.transaction():
            await self._save(records)

    async def save_label(self, label: PreferenceLabel, expected_revision: int) -> PreferenceLabel:
        self._writer()
        async with self.sessions.transaction():
            async with self.sessions.connection.execute(
                "SELECT payload FROM preference_labels WHERE comparison_id=?",
                (label.comparison_id,),
            ) as cursor:
                row = await cursor.fetchone()
            previous = PreferenceLabel.model_validate_json(row[0]) if row else None
            updated = revised(label, previous, expected_revision)
            await self._save((updated,))
            return updated

    async def delete(self, table: str, identifier: str) -> None:
        if table not in ("preference_datasets", "preference_comparisons"):
            raise ValueError("Delete a dataset or comparison")
        self._writer()
        async with self.sessions.transaction():
            previous = await self._get(table, identifier)
            await self.sessions.connection.execute(f"DELETE FROM {table} WHERE id=?", (identifier,))
            if table == "preference_comparisons" and previous:
                await self.sessions.connection.execute(
                    "DELETE FROM preference_examples WHERE id=? AND NOT EXISTS (SELECT 1 FROM preference_comparisons WHERE example_id=?)",
                    (previous.example_id, previous.example_id),
                )

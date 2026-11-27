"""Storage adapters share M4's connection, transactions and execution-service lease."""

from __future__ import annotations

from copy import deepcopy
from typing import Protocol

from ..sessions.memory import MemoryRepository
from ..sessions.models import Record, now
from ..sessions.policy import canonical
from ..sessions.repository import SessionBusy, StorageError
from .models import PREFERENCE_TYPES, LabelRevision, PreferenceLabel


class PreferenceRepository(Protocol):
    persistent: bool

    async def open(self) -> None: ...
    async def aclose(self) -> None: ...
    async def get(self, table: str, identifier: str) -> Record | None: ...
    async def list(
        self, table: str, *, parent_id: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[Record]: ...
    async def save(self, *records: Record) -> None: ...
    async def save_label(
        self, label: PreferenceLabel, expected_revision: int
    ) -> PreferenceLabel: ...
    async def delete(self, table: str, identifier: str) -> None: ...


def table_for(record: Record) -> str:
    return next(t for t, cls in PREFERENCE_TYPES.items() if isinstance(record, cls))


def revised(
    label: PreferenceLabel, previous: PreferenceLabel | None, expected: int
) -> PreferenceLabel:
    if (previous.revision if previous else 0) != expected:
        raise SessionBusy("Preference changed in another view; reload before saving")
    if previous:
        snapshot = LabelRevision(
            revision=previous.revision,
            review_blind=previous.review_blind,
            outcome=previous.outcome,
            chosen_candidate_id=previous.chosen_candidate_id,
            rejected_candidate_id=previous.rejected_candidate_id,
            reason=previous.reason,
            tags=previous.tags,
            timestamp=previous.updated_at,
        )
        return label.model_copy(
            update={
                "id": previous.id,
                "review_blind": False,
                "revision": previous.revision + 1,
                "created_at": previous.created_at,
                "history": (*previous.history, snapshot),
                "updated_at": now(),
            }
        )
    return label


def validate_update(previous: Record | None, record: Record) -> None:
    if previous is None:
        return
    table = table_for(record)
    if table == "preference_examples" and previous != record:
        raise StorageError("Shared contexts are immutable; create a new example")
    if (
        table == "preference_candidates"
        and previous.status in ("completed", "failed", "cancelled")
        and previous != record
    ):
        raise StorageError("Historical candidates are immutable; create a new comparison")
    if table == "preference_comparisons":
        if previous.model_dump(exclude={"status"}) != record.model_dump(exclude={"status"}):
            raise StorageError("Comparison identities and display order are immutable")
        if (
            previous.status in ("completed", "failed", "cancelled")
            and previous.status != record.status
        ):
            raise StorageError("Historical comparison status is immutable")


class MemoryPreferenceRepository:
    persistent = False

    def __init__(self, sessions: MemoryRepository | None = None) -> None:
        self.sessions = sessions or MemoryRepository()
        self.rows: dict[str, dict[str, Record]] = {table: {} for table in PREFERENCE_TYPES}
        self.lock = self.sessions.lock
        self.sessions.delete_handlers.append(self._delete_source)

    async def open(self) -> None:
        pass

    async def aclose(self) -> None:
        pass

    def _delete_source(self, session_id: str) -> None:
        for example in list(self.rows["preference_examples"].values()):
            if example.source_session_id == session_id:
                self._delete("preference_examples", example.id)

    def _delete(self, table: str, identifier: str) -> None:
        if table == "preference_datasets":
            for row in list(self.rows["preference_examples"].values()):
                if row.dataset_id == identifier:
                    self._delete("preference_examples", row.id)
        if table == "preference_examples":
            for row in list(self.rows["preference_comparisons"].values()):
                if row.example_id == identifier:
                    self._delete("preference_comparisons", row.id)
            self.rows["preference_candidates"] = {
                k: r
                for k, r in self.rows["preference_candidates"].items()
                if r.example_id != identifier
            }
        if table == "preference_comparisons":
            self.rows["preference_labels"] = {
                k: r
                for k, r in self.rows["preference_labels"].items()
                if r.comparison_id != identifier
            }
        self.rows[table].pop(identifier, None)

    async def delete(self, table: str, identifier: str) -> None:
        if table not in ("preference_datasets", "preference_comparisons"):
            raise ValueError("Delete a dataset or comparison")
        async with self.lock:
            row = self.rows[table].get(identifier)
            self._delete(table, identifier)
            if (
                table == "preference_comparisons"
                and row
                and not any(c.example_id == row.example_id for c in self.rows[table].values())
            ):
                self._delete("preference_examples", row.example_id)

    async def get(self, table: str, identifier: str) -> Record | None:
        if table not in PREFERENCE_TYPES:
            raise ValueError("Unknown preference table")
        async with self.lock:
            return deepcopy(self.rows[table].get(identifier))

    async def list(
        self, table: str, *, parent_id: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[Record]:
        validate_query(table, limit, offset)
        async with self.lock:
            rows = list(self.rows[table].values())
            if parent_id is not None:
                parent = parent_column(table)
                rows = [r for r in rows if getattr(r, parent) == parent_id]
            return deepcopy(
                sorted(rows, key=lambda r: (r.created_at, r.id))[offset : offset + limit]
            )

    def _save(self, records: tuple[Record, ...]) -> None:
        rows = deepcopy(self.rows)
        for record in records:
            table = table_for(record)
            record = PREFERENCE_TYPES[table].model_validate(record.model_dump(mode="json"))
            canonical(record.model_dump(mode="json"))
            if table == "preference_examples":
                if record.dataset_id not in rows["preference_datasets"]:
                    raise StorageError("Unknown preference dataset")
                if (
                    record.source_session_id
                    and record.source_session_id not in self.sessions.rows["sessions"]
                ):
                    raise StorageError("Source session was deleted")
            if (
                table in ("preference_candidates", "preference_comparisons")
                and record.example_id not in rows["preference_examples"]
            ):
                raise StorageError("Unknown preference context")
            if table == "preference_comparisons" and any(
                c not in rows["preference_candidates"] for c in record.candidate_ids
            ):
                raise StorageError("Unknown candidate")
            if (
                table == "preference_labels"
                and record.comparison_id not in rows["preference_comparisons"]
            ):
                raise StorageError("Unknown comparison")
            previous = rows[table].get(record.id)
            validate_update(previous, record)
            rows[table][record.id] = record.model_copy(deep=True)
        self.rows = rows

    async def save(self, *records: Record) -> None:
        async with self.lock:
            self._save(records)

    async def save_label(self, label: PreferenceLabel, expected_revision: int) -> PreferenceLabel:
        async with self.lock:
            previous = next(
                (
                    r
                    for r in self.rows["preference_labels"].values()
                    if r.comparison_id == label.comparison_id
                ),
                None,
            )
            updated = revised(label, previous, expected_revision)
            self._save((updated,))
            return updated.model_copy(deep=True)


def validate_query(table: str, limit: int, offset: int) -> None:
    if table not in PREFERENCE_TYPES or not 1 <= limit <= 1000 or offset < 0:
        raise ValueError("Invalid preference query")


def parent_column(table: str) -> str:
    return {
        "preference_examples": "dataset_id",
        "preference_comparisons": "dataset_id",
        "preference_candidates": "example_id",
        "preference_labels": "comparison_id",
    }[table]

"""Reusable model-only preference collection; no inference SDK/Studio import required."""

from .generator import CandidateGenerator
from .models import (
    CandidateResponse,
    PreferenceComparison,
    PreferenceDataset,
    PreferenceExample,
    PreferenceLabel,
)
from .repository import MemoryPreferenceRepository, PreferenceRepository
from .service import PreferenceService

__all__ = [
    "CandidateGenerator",
    "CandidateResponse",
    "MemoryPreferenceRepository",
    "PreferenceComparison",
    "PreferenceDataset",
    "PreferenceExample",
    "PreferenceLabel",
    "PreferenceRepository",
    "PreferenceService",
    "SQLitePreferenceRepository",
]


def __getattr__(name: str):
    if name == "SQLitePreferenceRepository":
        from .sqlite import SQLitePreferenceRepository

        return SQLitePreferenceRepository
    raise AttributeError(name)

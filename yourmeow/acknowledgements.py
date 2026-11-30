"""Optional semantic selection of authored filler; never generates or executes actions."""

import math
from time import monotonic

from pydantic import BaseModel, ConfigDict, Field

from .cache.service import Embedder


class AcknowledgementChoice(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    text: str | None = Field(default=None, min_length=1, max_length=200)
    source: str = "static"
    category: str | None = None
    similarity: float | None = None
    margin: float | None = None
    selection_seconds: float = 0
    fallback_reason: str | None = None

    def metadata(self):
        return self.model_dump(mode="json", exclude={"text"})


class AcknowledgementCategory(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str
    examples: tuple[str, ...] = Field(min_length=1)
    # Empty phrases deliberately suppress filler, e.g. when the other party asks to hold.
    phrases: tuple[str, ...] = ()


def cosine(a, b):
    if len(a) != len(b):
        raise ValueError("Embedding dimensions differ")
    denominator = math.sqrt(sum(x * x for x in a) * sum(x * x for x in b))
    if not denominator:
        raise ValueError("Zero embedding vector")
    return sum(x * y for x, y in zip(a, b, strict=True)) / denominator


class SemanticAcknowledgements:
    """Application-owned catalog. Initialize once before foreground requests.

    Embeddings select wording only, never reasoning policy, tools or task outcomes.
    Scores are uncalibrated similarities. The consumer owns phrases and examples.
    """

    def __init__(self, embedder: Embedder, categories, *, min_similarity=0.7, min_margin=0.03):
        self.embedder = embedder
        self.categories = tuple(AcknowledgementCategory.model_validate(c) for c in categories)
        if not 0 <= min_similarity <= 1 or not 0 <= min_margin <= 2:
            raise ValueError("Invalid acknowledgment similarity settings")
        self.min_similarity, self.min_margin = min_similarity, min_margin
        self.vectors = ()

    async def initialize(self):
        # Publish an immutable snapshot only when every exemplar is ready.
        vectors = []
        for category in self.categories:
            for example in category.examples:
                vectors.append((category, tuple(await self.embedder.embed(example))))
        self.vectors = tuple(vectors)

    async def select(self, text: str, *, variant: int = 0, fallback: str):
        started = monotonic()
        default = AcknowledgementChoice(text=fallback, source="neutral_fallback")
        if not self.vectors or len(text) > 1000:
            return default.model_copy(
                update={"fallback_reason": "catalog_unavailable_or_long_input"}
            )
        vector = await self.embedder.embed(text)
        ranked = {}
        categories = {}
        for category, exemplar in self.vectors:
            ranked[category.id] = max(ranked.get(category.id, -1), cosine(vector, exemplar))
            categories[category.id] = category
        order = sorted(ranked, key=ranked.get, reverse=True)
        best = order[0]
        score = ranked[best]
        margin = score - ranked[order[1]] if len(order) > 1 else None
        metadata = {
            "similarity": score,
            "margin": margin,
            "selection_seconds": monotonic() - started,
        }
        if score < self.min_similarity or (margin is not None and margin < self.min_margin):
            return default.model_copy(
                update={**metadata, "fallback_reason": "ambiguous_similarity"}
            )
        phrases = categories[best].phrases
        return AcknowledgementChoice(
            text=phrases[variant % len(phrases)] if phrases else None,
            source="semantic_catalog",
            category=best,
            **metadata,
        )

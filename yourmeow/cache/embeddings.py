"""Explicit local OpenAI-compatible embeddings; never downloads a model."""

import math
from urllib.parse import urlparse


class LocalEmbedder:
    """Caller owns the injected async HTTP client and its timeout/lifecycle."""

    def __init__(self, client, *, endpoint: str, model: str, prefix: str = ""):
        url = urlparse(endpoint)
        if (
            url.scheme not in {"http", "https"}
            or url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError("Embedding endpoint must be a local URL without credentials")
        if not model.strip():
            raise ValueError("An explicitly selected embedding model is required")
        self.client, self.endpoint, self.model = client, endpoint, model
        self.prefix = prefix

    async def verify_model(self) -> None:
        """Explicit startup check: some servers silently fall back for unknown IDs."""
        endpoint = self.endpoint.rsplit("/embeddings", 1)[0] + "/models"
        response = await self.client.get(endpoint)
        response.raise_for_status()
        available = response.json()["data"]
        selected = next((m for m in available if m.get("id") == self.model), None)
        if selected is None:
            raise ValueError("Embedding model is not registered by the local server")
        capabilities = selected.get("capabilities")
        if capabilities is not None and "embeddings" not in capabilities:
            raise ValueError("Selected local model does not advertise embeddings")

    async def embed(self, text: str) -> list[float]:
        response = await self.client.post(
            self.endpoint, json={"model": self.model, "input": self.prefix + text}
        )
        response.raise_for_status()
        values = response.json()["data"][0]["embedding"]
        if (
            not isinstance(values, list)
            or not values
            or any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in values
            )
        ):
            raise ValueError("Invalid embedding vector")
        return [float(value) for value in values]

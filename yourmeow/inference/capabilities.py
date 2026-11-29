"""Provider-specific discovery and validation, separate from agent orchestration."""

from time import monotonic

from pydantic import BaseModel, ConfigDict

from ..core.config import ModelConfig
from ..llm.errors import CapabilityError
from ..llm.providers import LOCAL


class ModelCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    thinking_modes: tuple[str, ...] = ()
    thinking_default: str | None = None
    engine_format: str | None = None
    context_length: int | None = None
    parallel: int | None = None
    quantization: str | None = None
    source: str = "unavailable"


def from_catalog(item: dict) -> ModelCapabilities:
    reason = item.get("capabilities", {}).get("reasoning", {})
    instances = item.get("loaded_instances", [])
    config = instances[0].get("config", {}) if instances else {}
    return ModelCapabilities(
        thinking_modes=tuple(v for v in reason.get("allowed_options", []) if v in ("off", "on")),
        thinking_default=reason.get("default"),
        engine_format=item.get("format"),
        context_length=config.get("context_length"),
        parallel=config.get("parallel"),
        quantization=item.get("quantization", {}).get("name"),
        source="lmstudio:/api/v1/models",
    )


class CapabilityResolver:
    """Per-backend bounded TTL cache; no process-global provider configuration."""

    def __init__(self) -> None:
        self.cache: dict[tuple[str, str], tuple[float, ModelCapabilities]] = {}

    async def resolve(self, model: ModelConfig) -> ModelCapabilities:
        if model.provider == "mlxserve":
            import httpx

            base = (str(model.base_url) if model.base_url else LOCAL[model.provider][1]).rstrip("/")
            headers = (
                {"Authorization": f"Bearer {model.api_key.get_secret_value()}"}
                if model.api_key
                else {}
            )
            try:
                async with httpx.AsyncClient(
                    timeout=5, follow_redirects=False, trust_env=False
                ) as client:
                    response = await client.get(base + "/models", headers=headers)
                    response.raise_for_status()
                    item = next(
                        row for row in response.json()["data"] if row.get("id") == model.name
                    )
                return ModelCapabilities(
                    thinking_modes=("off", "on"),
                    engine_format=item.get("meta", {}).get("engine"),
                    context_length=item.get("context_length"),
                    source="mlxserve:documented_enable_thinking_api;model_listing_verified",
                )
            except (
                httpx.HTTPError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                StopIteration,
            ):
                raise CapabilityError(
                    "Cannot find the selected model on MLX Serve; check its identifier and base URL"
                ) from None
        if model.provider not in ("lmstudio", "lm_studio"):
            raise CapabilityError(
                "Thinking controls are not verified for this provider; leave inference options unset"
            )
        import httpx

        base = (str(model.base_url) if model.base_url else LOCAL[model.provider][1]).rstrip("/")
        if not base.endswith("/v1"):
            raise CapabilityError(
                "LM Studio capability discovery requires an OpenAI-compatible /v1 base URL"
            )
        name = model.name.removeprefix(model.provider + "/").removeprefix("lm_studio/")
        key = base, name
        cached = self.cache.get(key)
        if cached and monotonic() - cached[0] < 60:
            return cached[1]
        headers = (
            {"Authorization": f"Bearer {model.api_key.get_secret_value()}"} if model.api_key else {}
        )
        try:
            async with httpx.AsyncClient(
                timeout=5, follow_redirects=False, trust_env=False
            ) as client:
                response = await client.get(base[:-3] + "/api/v1/models", headers=headers)
                response.raise_for_status()
                catalog = response.json()["models"]
            item = next(
                row
                for row in catalog
                if row.get("key") == name
                or any(i.get("id") == name for i in row.get("loaded_instances", []))
            )
            capabilities = from_catalog(item)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
            raise CapabilityError(
                "Cannot verify this model's thinking capability; refresh LM Studio or leave thinking at provider default"
            ) from None
        if len(self.cache) >= 64:
            self.cache.clear()
        self.cache[key] = monotonic(), capabilities
        return capabilities

    async def validate(self, model: ModelConfig) -> None:
        if model.inference is None or model.inference.thinking is None:
            return
        capabilities = await self.resolve(model)
        if model.inference.thinking not in capabilities.thinking_modes:
            raise CapabilityError(
                "The selected model does not advertise the requested thinking mode"
            )

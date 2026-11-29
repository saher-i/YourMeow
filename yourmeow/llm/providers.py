"""Central provider resolution. Never changes environment or falls back."""

import os
from typing import Any

from ..core.config import ModelConfig
from .errors import AuthenticationError, ConfigurationError

ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
}
LOCAL = {
    "mlxserve": ("openai", "http://127.0.0.1:11234/v1"),
    "ollama": ("ollama_chat", "http://localhost:11434"),
    "ollama_chat": ("ollama_chat", "http://localhost:11434"),
    "lmstudio": ("lm_studio", "http://localhost:1234/v1"),
    "lm_studio": ("lm_studio", "http://localhost:1234/v1"),
}


def resolve(config: ModelConfig) -> dict[str, Any]:
    provider = config.provider
    if (
        config.inference
        and config.inference.thinking is not None
        and provider not in ("lmstudio", "lm_studio", "mlxserve")
    ):
        raise ConfigurationError("Thinking options are not verified for this provider")
    if not provider.replace("_", "").isalnum():
        raise ConfigurationError("Provider must be a LiteLLM provider identifier.")
    name = config.name
    prefixes = {provider}
    if provider in LOCAL:
        prefixes |= {LOCAL[provider][0]}
    for prefix in prefixes:
        if name.startswith(prefix + "/"):
            name = name[len(prefix) + 1 :]
            break
    if not name:
        raise ConfigurationError("A model identifier is required.")
    resolved = LOCAL.get(provider, (provider, None))
    result: dict[str, Any] = {
        "model": f"{resolved[0]}/{name}",
        "num_retries": 0,
        "drop_params": False,
        "caching": False,
    }
    result["custom_llm_provider"] = resolved[0]
    base = str(config.base_url) if config.base_url else resolved[1]
    if base:
        result["api_base"] = base.rstrip("/")
    key = config.api_key.get_secret_value() if config.api_key else None
    if key is None and provider in ENV_KEYS:
        key = os.environ.get(ENV_KEYS[provider])
        if not key:
            raise AuthenticationError(f"Set {ENV_KEYS[provider]} or supply ModelConfig.api_key.")
    if key:
        result["api_key"] = key
    elif provider in LOCAL:
        result["api_key"] = "not-needed"
    for field, param in [
        ("temperature", "temperature"),
        ("max_tokens", "max_tokens"),
        ("request_timeout", "timeout"),
    ]:
        value = getattr(config, field)
        if value is not None:
            result[param] = value
    if config.inference and config.inference.thinking:
        result["extra_body"] = (
            {"enable_thinking": config.inference.thinking == "on"}
            if provider == "mlxserve"
            else {"reasoning_effort": "none" if config.inference.thinking == "off" else "high"}
        )
    return result

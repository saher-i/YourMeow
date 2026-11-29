"""Metadata-only local-server discovery; inference remains behind ExecutionBackend."""

from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..core.config import ModelConfig
from ..inference.capabilities import CapabilityResolver
from ..llm.errors import CapabilityError
from ..llm.providers import LOCAL
from .registry import AgentRegistry

LOCAL_DISCOVERY = {"lmstudio", "lm_studio", "mlxserve"}


class DiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    role: Literal["executor", "planner", "router"] = "executor"
    provider: Literal["lmstudio", "lm_studio", "mlxserve"]
    base_url: str | None = Field(default=None, max_length=1000)


class CapabilityRequest(DiscoveryRequest):
    name: str = Field(min_length=1, max_length=300)


def endpoint(model: ModelConfig) -> str:
    return (str(model.base_url) if model.base_url else LOCAL[model.provider][1]).rstrip("/")


def component_model(registration, role):
    if role == "planner" and registration.planning:
        return registration.planning.model
    if role == "router" and registration.planning and registration.planning.router:
        return registration.planning.router.model
    return registration.model


def routes(app: FastAPI, registry: AgentRegistry) -> None:
    resolver = CapabilityResolver()

    @app.post("/api/agents/{agent_id}/inference-capabilities")
    async def inference_capabilities(agent_id: str, command: CapabilityRequest) -> dict:
        registration = registry.agents.get(agent_id)
        if registration is None:
            raise HTTPException(404, "Unknown registered agent")
        source = component_model(registration, command.role)
        try:
            model = ModelConfig(
                provider=command.provider, name=command.name, base_url=command.base_url
            )
            if source.provider in LOCAL_DISCOVERY and endpoint(source) == endpoint(model):
                model = model.model_copy(update={"api_key": source.api_key})
            return (await resolver.resolve(model)).model_dump(mode="json")
        except ValidationError:
            raise HTTPException(422, "Invalid model capability settings") from None
        except CapabilityError:
            return {"thinking_modes": [], "thinking_default": None, "source": "unavailable"}

    @app.post("/api/agents/{agent_id}/models")
    async def discover(agent_id: str, command: DiscoveryRequest) -> dict:
        server = "MLX Serve" if command.provider == "mlxserve" else "LM Studio"
        registration = registry.agents.get(agent_id)
        if registration is None:
            raise HTTPException(404, "Unknown registered agent")
        source = component_model(registration, command.role)
        try:
            model = ModelConfig(
                provider=command.provider,
                name=source.name,
                base_url=command.base_url,
            )
        except ValidationError:
            raise HTTPException(
                422, f"Invalid {server} base URL; use its OpenAI-compatible /v1 URL"
            ) from None
        base = endpoint(model)
        headers = {}
        # Discovery obeys the same backend-owned credential isolation as execution.
        if source.provider in LOCAL_DISCOVERY and endpoint(source) == base and source.api_key:
            headers["Authorization"] = f"Bearer {source.api_key.get_secret_value()}"
        try:
            async with httpx.AsyncClient(
                timeout=5, follow_redirects=False, trust_env=False
            ) as client:
                response = await client.get(base + "/models", headers=headers)
            if response.status_code in (401, 403):
                raise HTTPException(
                    502,
                    f"{server} rejected server credentials; configure them on the Python host",
                )
            if response.status_code != 200:
                raise HTTPException(
                    502,
                    f"{server} model listing failed; check that the base URL ends in /v1",
                )
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                raise TypeError("Invalid model listing")
            identifiers = []
            for item in payload["data"]:
                if (
                    not isinstance(item, dict)
                    or not isinstance(item.get("id"), str)
                    or not item["id"].strip()
                ):
                    raise ValueError("Invalid model identifier")
                if item["id"] not in identifiers:
                    identifiers.append(item["id"])
        except httpx.RequestError:
            raise HTTPException(
                503, f"Cannot reach {server}; start its server or check the base URL"
            ) from None
        except (ValueError, TypeError):
            raise HTTPException(
                502,
                f"{server} returned an invalid model listing; enter a custom identifier or check the server",
            ) from None
        if command.role == "planner" and registration.planning is None:
            raise HTTPException(422, "Planner is not configured for this agent")
        if command.role == "router" and (
            registration.planning is None or registration.planning.router is None
        ):
            raise HTTPException(422, "Router is not configured for this agent")
        if command.role == "executor" and registration.allowed_models is not None:
            identifiers = [
                name
                for name in identifiers
                if (command.provider, name) in registration.allowed_models
            ]
        return {"provider": command.provider, "models": identifiers}

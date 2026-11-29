"""Explicit external agent factories. No imports of consumer applications."""

import re
from collections.abc import Callable
from dataclasses import dataclass

from ..core.agent import YourMeow
from ..core.config import ModelConfig
from ..planning import PlanningConfig
from .interaction import StudioInteraction
from .protocol import PublicModel


@dataclass(frozen=True)
class AgentRegistration:
    agent_id: str
    name: str
    factory: Callable[[ModelConfig], YourMeow]
    model: ModelConfig
    description: str
    examples: tuple[str, ...]
    allowed_models: tuple[tuple[str, str], ...] | None = None

    planning: PlanningConfig | None = None
    planner_models: tuple[ModelConfig, ...] = ()
    router_models: tuple[ModelConfig, ...] = ()
    interaction: StudioInteraction | None = None

    def permits(self, model: ModelConfig) -> bool:
        return self.allowed_models is None or (model.provider, model.name) in self.allowed_models

    def public(self) -> dict:
        return {
            "id": self.agent_id,
            "modes": self.interaction.modes() if self.interaction else [],
            "name": self.name,
            "description": self.description,
            "examples": self.examples,
            "allowed_models": self.allowed_models,
            "router_models": [
                {
                    k: v
                    for k, v in model.model_dump(mode="json").items()
                    if k in PublicModel.model_fields
                }
                for model in self.router_models
            ],
            "planner_models": [
                {
                    k: v
                    for k, v in model.model_dump(mode="json").items()
                    if k in PublicModel.model_fields
                }
                for model in self.planner_models
            ],
            "planning": {
                **self.planning.model_dump(mode="json", exclude={"model", "router"}),
                "router": {
                    **self.planning.router.model_dump(
                        mode="json", exclude={"model", "fallback_models"}
                    ),
                    "fallback_models": [
                        {
                            k: v
                            for k, v in model.model_dump(mode="json").items()
                            if k in PublicModel.model_fields
                        }
                        for model in self.planning.router.fallback_models
                    ],
                    "model": {
                        k: v
                        for k, v in self.planning.router.model.model_dump(mode="json").items()
                        if k in PublicModel.model_fields
                    },
                }
                if self.planning.router
                else None,
                "model": {
                    k: v
                    for k, v in self.planning.model.model_dump(mode="json").items()
                    if k in PublicModel.model_fields
                },
            }
            if self.planning
            else None,
            "model": PublicModel.model_validate(
                {
                    k: v
                    for k, v in self.model.model_dump(mode="json").items()
                    if k in PublicModel.model_fields
                }
            ).model_dump(mode="json"),
        }


class AgentRegistry:
    def __init__(self) -> None:
        self.agents: dict[str, AgentRegistration] = {}

    def register(self, registration: AgentRegistration) -> None:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", registration.agent_id):
            raise ValueError("Agent ID must use letters, numbers, underscores or hyphens")
        if registration.agent_id in self.agents:
            raise ValueError("Duplicate agent ID")
        if not registration.permits(registration.model):
            raise ValueError("Registered default model is outside its allowed models")
        self.agents[registration.agent_id] = registration

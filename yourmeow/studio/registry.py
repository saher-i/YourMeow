"""Explicit external agent factories. No imports of consumer applications."""

import re
from collections.abc import Callable
from dataclasses import dataclass

from ..core.agent import YourMeow
from ..core.config import ModelConfig
from .protocol import PublicModel


@dataclass(frozen=True)
class AgentRegistration:
    agent_id: str
    name: str
    factory: Callable[[ModelConfig], YourMeow]
    model: ModelConfig
    description: str
    examples: tuple[str, ...]

    def public(self) -> dict:
        return {
            "id": self.agent_id,
            "name": self.name,
            "description": self.description,
            "examples": self.examples,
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
        self.agents[registration.agent_id] = registration

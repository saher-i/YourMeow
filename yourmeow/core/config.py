"""Validated, provider-neutral configuration. Extend through subclassing."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ModelConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    provider: NonEmpty
    name: NonEmpty
    base_url: HttpUrl | None = None
    temperature: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_tokens: int | None = Field(default=None, gt=0)
    request_timeout: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class AgentConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    name: NonEmpty
    description: str | None = None
    version: NonEmpty = "0.1.0"
    model: ModelConfig

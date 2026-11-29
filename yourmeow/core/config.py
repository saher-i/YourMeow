"""Validated, provider-neutral configuration. Extend through subclassing."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    SecretStr,
    StringConstraints,
    model_validator,
)

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class InferenceOptions(BaseModel):
    """Explicit opt-in settings; support is checked at the provider boundary."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    thinking: Literal["off", "on"] | None = None


class ModelConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    api_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    provider: NonEmpty
    name: NonEmpty
    base_url: HttpUrl | None = None
    temperature: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_tokens: int | None = Field(default=None, gt=0)
    request_timeout: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    inference: InferenceOptions | None = None
    tool_calling: Literal["native", "structured"] = "native"

    @model_validator(mode="after")
    def safe_endpoint(self) -> "ModelConfig":
        if self.base_url and (
            self.base_url.username or self.base_url.password or self.base_url.query
        ):
            raise ValueError("base_url must not contain credentials or query parameters")
        return self


class AgentConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    name: NonEmpty
    description: str | None = None
    version: NonEmpty = "0.1.0"
    model: ModelConfig

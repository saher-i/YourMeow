"""Browser commands. Credentials are deliberately absent from public settings."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from ..core.config import InferenceOptions, ModelConfig

LOCAL_PROVIDERS = {"mock", "ollama", "ollama_chat", "lmstudio", "lm_studio"}


class PublicModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    provider: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=300)
    base_url: str | None = Field(default=None, max_length=1000)
    temperature: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_tokens: int | None = Field(default=None, gt=0)
    inference: InferenceOptions | None = None

    def validated(self) -> ModelConfig:
        return ModelConfig(**self.model_dump())


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=100)


class Start(Command):
    type: Literal["start_conversation"]
    agent_id: str = Field(min_length=1, max_length=100)
    recording_mode: Literal["off", "metadata", "full"] = "off"


class Attach(Command):
    type: Literal["attach_session"]
    conversation_id: str = Field(min_length=1, max_length=100)


class Send(Command):
    type: Literal["send_message"]
    conversation_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=32000)
    model: PublicModel | None = None
    allow_cloud: bool = False


class Cancel(Command):
    type: Literal["cancel_run"]
    conversation_id: str = Field(min_length=1, max_length=100)
    run_id: str = Field(min_length=1, max_length=100)


client_command = TypeAdapter(Annotated[Start | Attach | Send | Cancel, Field(discriminator="type")])


class ServerMessage(BaseModel):
    """Transport envelope; event contains a privacy-filtered RuntimeEvent projection."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["conversation_created", "runtime_event", "run_cancelled", "run_failed", "error"]
    conversation_id: str | None = None
    agent_id: str | None = None
    request_id: str | None = None
    run_id: str | None = None
    elapsed_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    recording_mode: str | None = None
    recording_status: str | None = None
    warning: str | None = None
    event: dict | None = None
    error: str | None = None

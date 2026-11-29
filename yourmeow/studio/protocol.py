"""Browser commands. Credentials are deliberately absent from public settings."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from ..core.config import InferenceOptions, ModelConfig

LOCAL_PROVIDERS = {"mock", "ollama", "ollama_chat", "lmstudio", "lm_studio", "mlxserve"}


class PublicModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    provider: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=300)
    base_url: str | None = Field(default=None, max_length=1000)
    temperature: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_tokens: int | None = Field(default=None, gt=0)
    inference: InferenceOptions | None = None
    tool_calling: Literal["native", "structured"] = "native"

    def validated(self) -> ModelConfig:
        return ModelConfig(**self.model_dump())


class PublicRouter(BaseModel):
    fallback_models: list[PublicModel] = Field(default_factory=list, max_length=3)
    route_format: Literal["named_routes"] = "named_routes"
    thinking_on_description: str | None = Field(default=None, min_length=1, max_length=300)
    thinking_off_description: str | None = Field(default=None, min_length=1, max_length=300)
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    enabled: bool = False
    model: PublicModel
    timeout_seconds: float = Field(default=15, gt=0, le=180, allow_inf_nan=False)

    def validated(self):
        from ..planning import RouterConfig

        return RouterConfig(
            **{**self.model_dump(exclude_none=True), "model": self.model.validated()}
        )


class PublicPlanning(BaseModel):
    router: PublicRouter | None = None
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    enabled: bool
    reasoning_mode: Literal["adaptive", "on", "off", "configured"]
    model: PublicModel
    timeout_seconds: float = Field(default=30, gt=0, le=180, allow_inf_nan=False)

    def validated(self):
        from ..planning import PlanningConfig

        return PlanningConfig(
            **{
                **self.model_dump(),
                "model": self.model.validated(),
                "router": self.router.validated() if self.router else None,
            }
        )


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=100)


class Start(Command):
    mode: str | None = Field(default=None, max_length=100)
    setup: dict | None = None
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
    planning: PublicPlanning | None = None
    allow_cloud: bool = False


class Cancel(Command):
    type: Literal["cancel_run"]
    conversation_id: str = Field(min_length=1, max_length=100)
    run_id: str = Field(min_length=1, max_length=100)


class InteractionCommand(Command):
    type: Literal["interaction_action"]
    conversation_id: str = Field(min_length=1, max_length=100)
    action: str = Field(min_length=1, max_length=100)
    payload: dict = Field(default_factory=dict)


client_command = TypeAdapter(
    Annotated[Start | Attach | Send | Cancel | InteractionCommand, Field(discriminator="type")]
)


class ServerMessage(BaseModel):
    """Transport envelope; event contains a privacy-filtered RuntimeEvent projection."""

    model_config = ConfigDict(extra="forbid")
    type: Literal[
        "conversation_created",
        "interaction_state",
        "runtime_event",
        "run_cancelled",
        "run_failed",
        "error",
    ]
    interaction: dict | None = None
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

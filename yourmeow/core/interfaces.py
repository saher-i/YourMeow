"""Backend contract. Streams end with one completed event; failures raise."""

from collections.abc import AsyncIterator, Sequence
from typing import Protocol

from .config import AgentConfig
from .models import AgentResponse, Message, StreamEvent, ToolDefinition


class ExecutionBackend(Protocol):
    async def run(
        self, *, config: AgentConfig, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> AgentResponse: ...
    def stream(
        self, *, config: AgentConfig, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> AsyncIterator[StreamEvent]: ...
    async def aclose(self) -> None: ...

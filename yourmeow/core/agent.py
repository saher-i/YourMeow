"""Small stateless agent facade with explicitly injected execution."""

from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing
from types import TracebackType
from typing import Self

from .config import AgentConfig
from .interfaces import ExecutionBackend
from .models import AgentResponse, Message, StreamEvent, ToolDefinition


class YourMeow:
    """Caller owns the backend unless owns_backend=True. Close after active calls finish."""

    def __init__(
        self, *, config: AgentConfig, backend: ExecutionBackend, owns_backend: bool = False
    ) -> None:
        self.config = config.model_copy(deep=True)
        self.backend = backend
        self._owns_backend = owns_backend
        self._closed = False

    def get_system_prompt(self) -> str:
        return f"You are {self.config.name}."

    def get_tools(self) -> Sequence[ToolDefinition]:
        return ()

    def _messages(self, message: str, history: Sequence[Message] = ()) -> tuple[Message, ...]:
        if self._closed:
            raise RuntimeError("Agent is closed")
        if not isinstance(message, str) or not message.strip():
            raise ValueError("message must be a nonempty string")
        return (
            Message(role="system", content=self.get_system_prompt()),
            *history,
            Message(role="user", content=message),
        )

    async def run(self, message: str, *, history: Sequence[Message] = ()) -> AgentResponse:
        return await self.backend.run(
            config=self.config,
            messages=self._messages(message, history),
            tools=tuple(self.get_tools()),
        )

    async def stream(
        self, message: str, *, history: Sequence[Message] = ()
    ) -> AsyncIterator[StreamEvent]:
        events = self.backend.stream(
            config=self.config,
            messages=self._messages(message, history),
            tools=tuple(self.get_tools()),
        )
        async with aclosing(events):
            async for event in events:
                yield event

    async def aclose(self) -> None:
        if not self._closed:
            if self._owns_backend:
                await self.backend.aclose()
            self._closed = True

    async def __aenter__(self) -> Self:
        if self._closed:
            raise RuntimeError("Agent is closed")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

"""Small stateless agent facade with explicitly injected execution."""

from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing
from types import TracebackType
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from ..runtime.models import AgentRuntime, ExecutionContext, RunResult, RuntimeEvent
    from ..tools import ExecutableTool

from .config import AgentConfig
from .interfaces import ExecutionBackend
from .models import AgentResponse, Message, StreamEvent, ToolDefinition


class YourMeow:
    """Caller owns the backend unless owns_backend=True. Close after active calls finish."""

    def __init__(
        self,
        *,
        config: AgentConfig,
        backend: ExecutionBackend,
        owns_backend: bool = False,
        runtime: "AgentRuntime | None" = None,
        owns_runtime: bool = False,
    ) -> None:
        self.config = config.model_copy(deep=True)
        self.backend = backend
        self.runtime = runtime
        self._owns_backend = owns_backend
        self._owns_runtime = owns_runtime
        self._closed = False

    def set_session_state(self, state: dict) -> None:
        """Optional consumer hook after acquiring the session execution boundary."""

    def get_session_state(self) -> dict | None:
        """Optional consumer-owned private interaction state, recorded under the session policy."""
        return None

    def get_system_prompt(self) -> str:
        return f"You are {self.config.name}."

    def get_tools(self) -> "Sequence[ToolDefinition | ExecutableTool]":
        return ()

    def _backend_tools(self) -> tuple[ToolDefinition, ...]:
        return tuple(
            entry if isinstance(entry, ToolDefinition) else entry.definition
            for entry in self.get_tools()
        )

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

    async def run(
        self,
        message: str,
        *,
        history: Sequence[Message] = (),
        context: "ExecutionContext | None" = None,
    ) -> "AgentResponse | RunResult":
        if self.runtime is not None:
            return await self.runtime.run(
                config=self.config,
                backend=self.backend,
                messages=self._messages(message, history),
                tools=tuple(self.get_tools()),
                **({"context": context} if context is not None else {}),
            )
        if context is not None:
            raise ValueError("Recording requires an agent runtime")
        return await self.backend.run(
            config=self.config,
            messages=self._messages(message, history),
            tools=self._backend_tools(),
        )

    async def stream(
        self,
        message: str,
        *,
        history: Sequence[Message] = (),
        context: "ExecutionContext | None" = None,
    ) -> "AsyncIterator[StreamEvent | RuntimeEvent]":
        if self.runtime is not None:
            events = self.runtime.stream(
                config=self.config,
                backend=self.backend,
                messages=self._messages(message, history),
                tools=tuple(self.get_tools()),
                **({"context": context} if context is not None else {}),
            )
        else:
            if context is not None:
                raise ValueError("Recording requires an agent runtime")
            events = self.backend.stream(
                config=self.config,
                messages=self._messages(message, history),
                tools=self._backend_tools(),
            )
        async with aclosing(events):
            async for event in events:
                yield event

    async def aclose(self) -> None:
        if not self._closed:
            try:
                if self._owns_runtime and callable(getattr(self.runtime, "aclose", None)):
                    await self.runtime.aclose()
            finally:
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

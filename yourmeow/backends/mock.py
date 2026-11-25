"""Explicit deterministic offline backend for examples and tests."""

import asyncio
from collections.abc import AsyncIterator, Sequence

from ..core.config import AgentConfig
from ..core.models import AgentResponse, Message, StreamEvent, ToolDefinition


class MockBackend:
    async def run(
        self, *, config: AgentConfig, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> AgentResponse:
        await asyncio.sleep(0)
        return AgentResponse(content=f"{config.name}: {messages[-1].content}")

    async def stream(
        self, *, config: AgentConfig, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> AsyncIterator[StreamEvent]:
        response = await self.run(config=config, messages=messages, tools=tools)
        for char in response.content:
            await asyncio.sleep(0)
            yield StreamEvent(type="text_delta", delta=char)
        yield StreamEvent(type="completed", response=response)

    async def aclose(self) -> None:
        """No resources are allocated."""

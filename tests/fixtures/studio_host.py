"""Explicit offline browser-test host using the actual runtime and tool executor."""

import asyncio
import json
import tempfile
from pathlib import Path
from uuid import uuid4

from yourmeow import AgentConfig, AgentResponse, MockBackend, ModelConfig, ToolCallRequest, YourMeow
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.studio import Studio
from yourmeow.tools import tool


@tool
def add_numbers(a: float, b: float) -> dict:
    """Add two numbers."""
    return {"sum": a + b}


class BrowserBackend(MockBackend):
    async def run(self, *, config, messages, tools):
        if messages[-1].role == "tool":
            value = json.loads(messages[-1].content)["output"]["sum"]
            return AgentResponse(
                content=f"The tool returned **{value:g}**.\n\n| Result | Value |\n|---|---|\n| Sum | {value:g} |\n\n```python\nprint({value:g})\n```"
            )
        text = messages[-1].content
        if text == "slow":
            await asyncio.sleep(30)
        if text == "fail":
            raise ConnectionError("private provider failure")
        if "tool" in text:
            count = 2 if "two" in text else 1
            return AgentResponse(
                content="",
                tool_calls=tuple(
                    ToolCallRequest(
                        id=str(uuid4()), name="add_numbers", arguments={"a": 2 + i, "b": 3}
                    )
                    for i in range(count)
                ),
            )
        if text == "remember":
            return AgentResponse(
                content="History: " + " | ".join(m.content for m in messages if m.role == "user")
            )
        return await super().run(config=config, messages=messages, tools=tools)


class Notebook(YourMeow):
    def get_tools(self):
        return (add_numbers,)


from yourmeow.sessions import SessionService
from yourmeow.sessions.sqlite import SQLiteRepository

_verification = tempfile.TemporaryDirectory(prefix="yourmeow-browser-")
studio = Studio(
    allowed_origins=("http://127.0.0.1:8001",),
    sessions=SessionService(SQLiteRepository(Path(_verification.name) / "sessions.sqlite3")),
)
studio.register_agent(
    agent_id="notebook",
    name="Notebook",
    description="An offline test agent using real graph execution.",
    model=ModelConfig(provider="mock", name="browser-test"),
    examples=("Use a tool",),
    factory=lambda model: Notebook(
        config=AgentConfig(name="Notebook", model=model),
        backend=BrowserBackend(),
        runtime=LangGraphRuntime(),
        owns_backend=True,
    ),
)
if __name__ == "__main__":
    try:
        studio.run(port=8001)
    finally:
        _verification.cleanup()

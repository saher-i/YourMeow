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

TOOL_EXECUTIONS = []
PREFERENCE_FAILURES = []


@tool
def add_numbers(a: float, b: float) -> dict:
    """Add two numbers."""
    TOOL_EXECUTIONS.append((a, b))
    return {"sum": a + b}


class BrowserBackend(MockBackend):
    async def run(self, *, config, messages, tools):
        # Explicit deterministic Preference Lab fixtures; never production responses.
        if config.model.name == "preference-proposal":
            return AgentResponse(
                content="",
                model="fixture-proposer",
                tool_calls=(
                    ToolCallRequest(id="proposal", name="add_numbers", arguments={"a": 2, "b": 3}),
                ),
            )
        if config.model.name == "preference-clarifier":
            return AgentResponse(content="Which numbers should I add?", model="fixture-clarifier")
        if config.model.name == "preference-text":
            return AgentResponse(
                content="I will assume the numbers are two and three.", model="fixture-assumer"
            )
        if config.model.name == "preference-wait":
            await asyncio.sleep(30)
        if config.model.name == "preference-retry":
            PREFERENCE_FAILURES.append(True)
            if len(PREFERENCE_FAILURES) == 1:
                raise ConnectionError("private fixture provider details")
            return AgentResponse(content="Explicitly regenerated fixture response.")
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
# Explicit scripted planner fixture for UI contract testing, not a real routing policy.
from yourmeow.planning import PlanCat, PlanningConfig, ReasoningRouter, RouterConfig


class BrowserPlanner(MockBackend):
    async def run(self, **kwargs):
        assert not kwargs["tools"]
        return AgentResponse(
            content=json.dumps(
                {
                    "complexity": "simple",
                    "thinking": "off",
                    "justification": "Scripted browser fixture.",
                    "checklist": [],
                    "constraints": [],
                    "missing_information": [],
                }
            )
        )


class BrowserRouter(MockBackend):
    async def run(self, **kwargs):
        assert not kwargs["tools"]
        content = kwargs["messages"][-1].content
        named = "<conversation>" in content
        conversation = (
            json.loads(content.split("<conversation>\n", 1)[1].split("\n</conversation>", 1)[0])
            if named
            else json.loads(content)["conversation"]
        )
        latest = conversation[-1]["content"]
        if latest == "slow route":
            await asyncio.sleep(30)
        if latest == "fail route":
            raise RuntimeError("private router fixture failure")
        return AgentResponse(
            content=json.dumps(
                {"route": "thinking_off" if latest == "hello" else "thinking_on"}
                if named
                else {"requires_thinking": latest != "hello"}
            )
        )


_planning = PlanningConfig(
    enabled=True,
    reasoning_mode="adaptive",
    model=ModelConfig(provider="mock", name="fixture-planner"),
    router=RouterConfig(enabled=False, model=ModelConfig(provider="mock", name="fixture-router")),
)
studio.register_agent(
    agent_id="planned-notebook",
    name="Plan notebook",
    model=ModelConfig(provider="mock", name="browser-test"),
    planning=_planning,
    factory=lambda model: Notebook(
        config=AgentConfig(name="Plan notebook", model=model),
        backend=BrowserBackend(),
        runtime=LangGraphRuntime(
            planner=PlanCat(BrowserPlanner()),
            router=ReasoningRouter(BrowserRouter()),
            planning=_planning,
        ),
    ),
)
studio.app.get("/verification/tool-count")(lambda: {"count": len(TOOL_EXECUTIONS)})

if __name__ == "__main__":
    try:
        studio.run(port=8001)
    finally:
        _verification.cleanup()

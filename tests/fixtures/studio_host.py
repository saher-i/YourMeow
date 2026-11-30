"""Explicit offline browser-test host using the actual runtime and tool executor."""

import asyncio
import json
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from yourmeow import (
    AgentConfig,
    AgentResponse,
    MockBackend,
    ModelConfig,
    StreamEvent,
    ToolCallRequest,
    YourMeow,
)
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
    def prepare_invocation(self, *, config, messages, tools):
        from yourmeow.llm.structured import ActionProtocol, PreparedInvocation

        if config.model.tool_calling == "structured":
            protocol = ActionProtocol(tools)
            return PreparedInvocation(protocol.messages(messages), (), protocol.schema, protocol)
        return PreparedInvocation(tuple(messages), tuple(tools))

    async def run(self, *, config, messages, tools):
        result = await self._fixture_response(config=config, messages=messages, tools=tools)
        if config.model.tool_calling == "native":
            return result
        # Explicit scripted model fixture, not a claim of engine grammar masking.
        from yourmeow.llm.structured import ActionProtocol, canonical

        action = (
            {
                "action": "tool_calls",
                "calls": [
                    {"tool_name": t.name, "arguments": t.arguments} for t in result.tool_calls
                ],
            }
            if result.tool_calls
            else {"action": "respond", "content": result.content}
        )
        return ActionProtocol(tools).decode(
            result.model_copy(update={"content": canonical(action), "tool_calls": ()})
        )

    async def stream(self, *, config, messages, tools):
        if messages[-1].content == "stream fixture":
            yield StreamEvent(type="text_delta", delta="Hello")
            await asyncio.sleep(2)
            yield StreamEvent(type="text_delta", delta=" streamed.")
            yield StreamEvent(type="completed", response=AgentResponse(content="Hello streamed."))
            return
        async for event in super().stream(config=config, messages=messages, tools=tools):
            yield event

    async def _fixture_response(self, *, config, messages, tools):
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
        if any(m.role == "user" and m.content == "loop fixture" for m in messages):
            return AgentResponse(
                content="",
                tool_calls=(
                    ToolCallRequest(
                        id=str(uuid4()), name="add_numbers", arguments={"a": 2, "b": 3}
                    ),
                ),
            )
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
from yourmeow.cache import CacheCat, CacheEntry, CacheRequest, CacheStore
from yourmeow.runtime.models import AcknowledgementConfig

_cache = CacheCat(CacheStore(Path(_verification.name) / "cache.sqlite3"))


@asynccontextmanager
async def cache_resources():
    await _cache.seed(
        [
            CacheEntry(
                scope="browser-fixture-v1",
                request="cached greeting fixture",
                response="Reviewed cached hello.",
                review_status="approved",
                reviewed_by="synthetic_browser_fixture",
                provenance="Deterministic UI fixture, not live model evidence.",
            )
        ]
    )
    yield


studio = Studio(
    resources=cache_resources,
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
        conversation = json.loads(
            content.split("<conversation>\n", 1)[1].split("\n</conversation>", 1)[0]
        )
        latest = conversation[-1]["content"]
        if latest == "slow route":
            await asyncio.sleep(30)
        if latest == "fail route":
            raise RuntimeError("private router fixture failure")
        return AgentResponse(
            content=json.dumps({"route": "thinking_off" if latest == "hello" else "thinking_on"})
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


class InteractiveNotebook(Notebook):
    def set_session_state(self, state):
        self.state = state

    def get_session_state(self):
        return self.state


class WorkspaceExtension:
    """Domain-neutral UI fixture exercising real session control and persistence."""

    def modes(self):
        return [{"id": "default", "label": "Default"}, {"id": "work", "label": "Work"}]

    def initialize(self, mode=None, setup=None):
        return {"mode": mode or "default", "state": {"ready": False}}

    def apply(self, state, action, payload):
        if action != "configure" or not payload.get("authorized"):
            raise ValueError("Setup authorization required")
        return {**state, "state": {**payload, "ready": True}}

    def bind(self, agent, state):
        agent.set_session_state(state)

    def view(self, state):
        ready = state.get("state", {}).get("ready", False)
        if state.get("mode") == "default":
            return {"mode": "default", "can_send": True}
        return {
            "mode": "work",
            "title": "Private workspace",
            "status": "active" if ready else "setup",
            "can_send": ready,
            "expanded": True,
            "user_label": "Participant",
            "plain_text": True,
            "setup_action": "configure",
            "setup_submit_label": "Review setup",
            "setup_schema": None
            if ready
            else {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "title": "Subject"},
                    "authorized": {"type": "boolean", "title": "Authorized", "default": False},
                },
            },
            "fields": {"Retained setup": state.get("state", {})},
        }


studio.register_agent(
    agent_id="interactive-notebook",
    name="Interactive notebook",
    model=ModelConfig(provider="mock", name="browser-test"),
    factory=lambda model: InteractiveNotebook(
        config=AgentConfig(name="Interactive notebook", model=model),
        backend=BrowserBackend(),
        runtime=LangGraphRuntime(),
    ),
    interaction=WorkspaceExtension(),
)


class AcknowledgingBackend(BrowserBackend):
    async def stream(self, **kwargs):
        await asyncio.sleep(1.5)
        yield StreamEvent(type="completed", response=AgentResponse(content="Final fixture answer."))


async def fixture_acknowledgement(messages):
    from yourmeow.acknowledgements import AcknowledgementChoice

    return AcknowledgementChoice(
        text="Let me review those terms.", source="fixture_catalog", category="offer"
    )


studio.register_agent(
    agent_id="cache-notebook",
    name="Cache notebook",
    model=ModelConfig(provider="mock", name="browser-test"),
    factory=lambda model: Notebook(
        config=AgentConfig(name="Cache notebook", model=model),
        backend=AcknowledgingBackend(),
        runtime=LangGraphRuntime(
            cache=_cache,
            cache_request=lambda msgs: CacheRequest(
                scope="browser-fixture-v1", text=msgs[-1].content
            ),
            acknowledgement=AcknowledgementConfig(text="Hmm, let me think.", delay_seconds=0.1),
            acknowledgement_selector=fixture_acknowledgement,
        ),
    ),
)


if __name__ == "__main__":
    try:
        studio.run(port=8001)
    finally:
        _verification.cleanup()

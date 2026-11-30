import asyncio
from contextlib import aclosing

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("jsonschema")

from yourmeow import (
    AgentConfig,
    AgentResponse,
    Message,
    MockBackend,
    ModelConfig,
    ToolCallRequest,
    YourMeow,
)
from yourmeow.runtime import RuntimeConfig
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.tools import ToolExecutor, ToolRegistry, tool


def config():
    return AgentConfig(name="Test", model=ModelConfig(provider="mock", name="script"))


@tool
def add(a: float, b: float = 1) -> dict:
    """Add numbers."""
    return {"sum": a + b}


def call(ident="one", name="add", **args):
    return ToolCallRequest(id=ident, name=name, arguments=args or {"a": 2, "b": 3})


class Script(MockBackend):
    def __init__(self, responses):
        self.responses = iter(responses)
        self.inputs = []

    async def run(self, *, config, messages, tools):
        self.inputs.append(list(messages))
        return next(self.responses)


async def execute(backend, *, limits=None, tools=(add,), history=()):
    runtime = LangGraphRuntime(limits)
    return await runtime.run(
        config=config(),
        backend=backend,
        messages=[*history, Message(role="user", content="go")],
        tools=tools,
    )


async def test_text_mock_and_agent_facade():
    agent = YourMeow(config=config(), backend=MockBackend(), runtime=LangGraphRuntime())
    result = await agent.run("hello")
    assert result.status == "completed"
    assert result.response.content == "Test: hello"
    assert result.model_calls == 1 and result.tool_calls == 0


async def test_protocol_multiple_rounds():
    backend = Script(
        [
            AgentResponse(content="thinking", tool_calls=(call(), call("two"))),
            AgentResponse(content="", tool_calls=(call("three"),)),
            AgentResponse(content="done"),
        ]
    )
    result = await execute(backend, history=[Message(role="system", content="context")])
    assert result.status == "completed"
    assert result.model_calls == 3 and result.tool_calls == 3
    assert [m.role for m in backend.inputs[1]] == ["system", "user", "assistant", "tool", "tool"]
    assert backend.inputs[1][2].content == "thinking"
    assert backend.inputs[1][2].tool_calls[0].id == "one"
    assert [m.tool_call_id for m in backend.inputs[1][-2:]] == ["one", "two"]
    assert '"sum":5' in backend.inputs[1][-1].content
    assert len(result.messages) == 8
    assert result.response.content == "done"


def test_registry():
    registry = ToolRegistry([add])
    assert registry.lookup("add") is add
    assert registry.lookup("ADD") is None
    assert registry.definitions()[0].input_schema["additionalProperties"] is False
    with pytest.raises(ValueError, match="Duplicate"):
        registry.register(add)
    assert ToolRegistry().lookup("add") is None


@pytest.mark.parametrize(
    "name,args,error",
    [
        ("missing", {"a": 1}, "unknown_tool"),
        ("add", {"b": 1}, "invalid_arguments"),
        ("add", {"a": "1"}, "invalid_arguments"),
        ("add", {"a": 1, "extra": 2}, "invalid_arguments"),
    ],
)
async def test_invalid_inputs(name, args, error):
    result = await ToolExecutor(ToolRegistry([add])).execute(
        ToolCallRequest(id="id", name=name, arguments=args)
    )
    assert not result.success and result.error == error and result.tool_call_id == "id"


async def test_async_timeout_failure_and_output():
    @tool
    async def slow() -> str:
        """Slow."""
        await asyncio.sleep(2)
        return "late"

    @tool
    async def broken() -> str:
        """Broken."""
        raise RuntimeError("secret")

    @tool
    def invalid() -> object:
        """Invalid."""
        return object()

    executor = ToolExecutor(ToolRegistry([slow, broken, invalid]), default_timeout=0.01)
    for entry, error in [
        (slow, "tool_timeout"),
        (broken, "tool_failure"),
        (invalid, "invalid_output"),
    ]:
        result = await executor.execute(
            ToolCallRequest(id="x", name=entry.definition.name, arguments={})
        )
        assert result.error == error and "secret" not in result.model_dump_json()
    valid = await ToolExecutor(ToolRegistry([add])).execute(call())
    assert valid.success and valid.output == {"sum": 5} and valid.duration_seconds >= 0


@pytest.mark.parametrize(
    "limits",
    [
        RuntimeConfig(max_model_calls=1),
        RuntimeConfig(max_tool_calls=0),
        RuntimeConfig(max_tools_per_turn=1),
    ],
)
async def test_limits(limits):
    backend = Script([AgentResponse(content="", tool_calls=(call(), call("two")))])
    result = await execute(backend, limits=limits)
    assert result.status == "limit_exceeded" and result.tool_calls == 0
    assert len(backend.inputs) == 1


async def test_invalid_recovery_and_bound():
    bad = ToolCallRequest(id="bad", name="unknown", arguments={})
    backend = Script([AgentResponse(content="", tool_calls=(bad,)) for _ in range(4)])
    result = await execute(backend, limits=RuntimeConfig(max_model_calls=3))
    assert result.status == "limit_exceeded" and result.model_calls == 3
    assert result.tool_calls == 2
    assert "unknown_tool" in backend.inputs[1][-1].content


async def test_total_timeout():
    class Slow(MockBackend):
        async def run(self, **kwargs):
            await asyncio.sleep(5)

    result = await execute(Slow(), limits=RuntimeConfig(max_execution_seconds=0.02))
    assert result.status == "limit_exceeded" and result.error == "execution_timeout"


async def test_concurrent_isolation():
    runtime = LangGraphRuntime()

    async def run(text):
        return await runtime.run(
            config=config(),
            backend=MockBackend(),
            messages=[Message(role="user", content=text)],
            tools=[],
        )

    a, b = await asyncio.gather(run("a"), run("b"))
    assert a.run_id != b.run_id
    assert a.response.content == "Test: a" and b.response.content == "Test: b"


async def test_stream_lifecycle():
    backend = Script(
        [AgentResponse(content="", tool_calls=(call(),)), AgentResponse(content="final")]
    )
    events = [
        e
        async for e in LangGraphRuntime().stream(
            config=config(),
            backend=backend,
            messages=[Message(role="user", content="go")],
            tools=[add],
        )
    ]
    kinds = [e.type for e in events]
    assert (
        kinds.index("tool_requested") < kinds.index("tool_started") < kinds.index("tool_completed")
    )
    assert kinds[-2:] == ["final_response", "run_completed"]
    assert sum(e.model_event.delta == "f" for e in events if e.model_event) == 1
    assert all(e.provisional for e in events if e.type == "model_event")
    assert events[-1].result.response.content == "final"


async def test_cancel_async_tool():
    entered = asyncio.Event()
    cancelled = asyncio.Event()
    later_calls = []

    @tool
    def add(a: float, b: float) -> dict:
        """Should never execute after cancellation."""
        later_calls.append(True)
        return {"sum": a + b}

    @tool
    async def waiting() -> str:
        """Wait."""
        entered.set()
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.set()
        return "done"

    backend = Script(
        [
            AgentResponse(
                content="",
                tool_calls=(ToolCallRequest(id="w", name="waiting", arguments={}), call()),
            )
        ]
    )
    task = asyncio.create_task(execute(backend, tools=(waiting, add)))
    await asyncio.wait_for(entered.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert cancelled.is_set()
    assert later_calls == []
    assert len(backend.inputs) == 1


async def test_cancel_model_stream_and_early_close():
    closed = asyncio.Event()
    entered = asyncio.Event()

    class Waiting(MockBackend):
        async def stream(self, **kwargs):
            try:
                entered.set()
                await asyncio.sleep(10)
                yield
            finally:
                closed.set()

    async def consume():
        async for _ in LangGraphRuntime().stream(
            config=config(), backend=Waiting(), messages=[], tools=[]
        ):
            pass

    task = asyncio.create_task(consume())
    await asyncio.wait_for(entered.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set()
    async with aclosing(
        LangGraphRuntime().stream(
            config=config(),
            backend=MockBackend(),
            messages=[Message(role="user", content="hello")],
            tools=[],
        )
    ) as events:
        assert (await anext(events)).type == "run_started"


async def test_custom_graph():
    from langgraph.graph import START, StateGraph

    from yourmeow.runtime import AgentState

    class CustomState(AgentState):
        retrieved: str

    class Custom(LangGraphRuntime):
        def build_graph(self, model_node, tool_node, route):
            from langgraph.graph import END

            graph = StateGraph(CustomState)

            async def retrieve(state):
                return {
                    "retrieved": "context",
                    "messages": [Message(role="system", content="retrieved"), *state["messages"]],
                }

            graph.add_node("retrieve", retrieve)
            graph.add_node("model", model_node)
            graph.add_node("tools", tool_node)
            graph.add_edge(START, "retrieve")
            graph.add_edge("retrieve", "model")
            graph.add_conditional_edges("model", route, {"tools": "tools", "end": END})
            graph.add_edge("tools", "model")
            return graph

    backend = Script([AgentResponse(content="done")])
    result = await Custom().run(config=config(), backend=backend, messages=[], tools=[])
    assert result.status == "completed"
    assert backend.inputs[0][0].content == "retrieved"


async def test_provider_failure_and_invalid_execution_event():
    class Broken(MockBackend):
        async def run(self, **kwargs):
            raise RuntimeError("confidential")

    result = await execute(Broken())
    assert result.status == "failed" and result.error == "RuntimeError"
    assert "confidential" not in result.model_dump_json()
    backend = Script(
        [
            AgentResponse(content="", tool_calls=(call(name="unregistered"),)),
            AgentResponse(content="recovered"),
        ]
    )
    events = [
        e
        async for e in LangGraphRuntime().stream(
            config=config(), backend=backend, messages=[], tools=[add]
        )
    ]
    assert "tool_started" not in [e.type for e in events]
    assert any(e.type == "tool_failed" and e.error == "unknown_tool" for e in events)
    assert events[-1].result.status == "completed"


async def test_sync_timeout_is_not_retried():
    import threading

    started = threading.Event()
    finished = threading.Event()
    calls = []

    @tool
    def blocking() -> str:
        """Blocking test tool."""
        calls.append("started")
        started.set()
        finished.wait(0.2)
        return "done"

    executor = ToolExecutor(ToolRegistry([blocking]), default_timeout=0.01)
    try:
        result = await executor.execute(ToolCallRequest(id="block", name="blocking", arguments={}))
        assert result.error == "tool_timeout" and calls == ["started"]
        assert started.is_set() and not finished.is_set()
    finally:
        finished.set()


async def test_bad_json_numbers_and_tool_value_error():
    result = await ToolExecutor(ToolRegistry([add])).execute(call(a=float("nan")))
    assert result.error == "invalid_arguments"

    @tool
    def broken() -> str:
        """Raise an implementation error."""
        raise ValueError("secret")

    result = await ToolExecutor(ToolRegistry([broken])).execute(
        ToolCallRequest(id="x", name="broken", arguments={})
    )
    assert result.error == "tool_failure"


async def test_direct_executable_schema_and_argument_copy():
    class Agent(YourMeow):
        def get_tools(self):
            return (add,)

    class Backend(MockBackend):
        async def run(self, *, config, messages, tools):
            assert tools[0] == add.definition
            return AgentResponse(content="direct")

    assert (await Agent(config=config(), backend=Backend()).run("go")).content == "direct"

    @tool
    def mutate(data: dict) -> str:
        """Mutate local input only."""
        data["changed"] = True
        return "done"

    request = ToolCallRequest(id="m", name="mutate", arguments={"data": {"value": 1}})
    result = await ToolExecutor(ToolRegistry([mutate])).execute(request)
    assert result.success and request.arguments == {"data": {"value": 1}}


@pytest.mark.parametrize("streaming", [False, True])
async def test_trusted_tool_final_response_skips_model(streaming):
    from dataclasses import replace

    direct = replace(add, final_response=lambda result: "Done.")
    backend = Script([AgentResponse(content="", tool_calls=(call(),))])
    runtime = LangGraphRuntime()
    kwargs = {
        "config": config(),
        "backend": backend,
        "messages": [Message(role="user", content="go")],
        "tools": [direct],
    }
    if streaming:
        events = [e async for e in runtime.stream(**kwargs)]
        result = events[-1].result
        assert sum(e.type == "tool_response" for e in events) == 1
    else:
        result = await runtime.run(**kwargs)
    assert result.status == "completed"
    assert result.response.content == "Done."
    assert result.model_calls == result.tool_calls == 1
    assert [m.role for m in result.messages] == ["user", "assistant", "tool", "assistant"]
    assert len(backend.inputs) == 1


@pytest.mark.parametrize("invalid", [True, False])
async def test_tool_final_response_failure_or_decline_continues(invalid):
    from dataclasses import replace

    seen = []
    direct = replace(add, final_response=lambda result: seen.append(result))
    request = call(a="bad") if invalid else call()
    backend = Script(
        [AgentResponse(content="", tool_calls=(request,)), AgentResponse(content="Clarify.")]
    )
    result = await execute(backend, tools=[direct])
    assert result.response.content == "Clarify."
    assert result.model_calls == 2
    assert len(seen) == (0 if invalid else 1)


@pytest.mark.parametrize("failed_sibling", [False, True])
async def test_batch_does_not_hide_failures_or_conflicting_replies(failed_sibling):
    from dataclasses import replace

    direct = replace(add, final_response=lambda result: "Done.")
    second = call(ident="two", a="bad") if failed_sibling else call(ident="two", a=4)
    backend = Script(
        [
            AgentResponse(content="", tool_calls=(call(), second)),
            AgentResponse(content="Review results."),
        ]
    )
    result = await execute(backend, tools=[direct])
    assert result.response.content == "Review results."
    assert result.model_calls == 2 and result.tool_calls == 2
    assert len([m for m in result.messages if m.role == "tool"]) == 2

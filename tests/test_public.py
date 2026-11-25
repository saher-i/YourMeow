import socket

import pytest
from pydantic import ValidationError

from yourmeow import AgentConfig, Message, MockBackend, ModelConfig, ToolDefinition, YourMeow


def config(name="Demo"):
    return AgentConfig(name=name, model=ModelConfig(provider="mock", name="echo"))


@pytest.mark.parametrize(
    "fields",
    [{"name": ""}, {"max_tokens": 0}, {"request_timeout": -1}, {"unknown_setting": "value"}],
)
def test_config_validation(fields):
    with pytest.raises(ValidationError):
        ModelConfig(**({"provider": "mock", "name": "echo"} | fields))


def test_models():
    with pytest.raises(ValidationError):
        Message(role="invalid", content="x")
    a = ToolDefinition(name="a", description="a")
    b = ToolDefinition(name="b", description="b")
    a.input_schema["extra"] = True
    assert "extra" not in b.input_schema


async def test_offline_execution_and_isolation(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network attempted")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    original = config()
    a = YourMeow(config=original, backend=MockBackend())
    b = YourMeow(config=config("Other"), backend=MockBackend())
    assert a.config is not original
    assert a.config.model is not original.model
    assert (await a.run("hello")).content == "Demo: hello"
    assert (await b.run("hello")).content == "Other: hello"
    events = [e async for e in a.stream("hello")]
    assert "".join(e.delta for e in events) == events[-1].response.content
    assert events[-1].type == "completed"
    await a.aclose()
    with pytest.raises(RuntimeError):
        await a.run("hello")
    assert (await b.run("hello")).content == "Other: hello"


async def test_extension_injection_and_errors():
    class Custom(YourMeow):
        def get_system_prompt(self):
            return "custom"

        def get_tools(self):
            return [ToolDefinition(name="lookup", description="Lookup")]

    class Backend(MockBackend):
        async def run(self, *, config, messages, tools):
            assert messages[0].content == "custom"
            assert tools[0].name == "lookup"
            raise LookupError("backend failure")

    agent = Custom(config=config(), backend=Backend())
    with pytest.raises(LookupError, match="backend failure"):
        await agent.run("hello")
    with pytest.raises(LookupError):
        _ = [e async for e in agent.stream("hello")]
    with pytest.raises(ValueError):
        await agent.run(" ")


async def test_lifecycle():
    class Backend(MockBackend):
        closed = 0

        async def aclose(self):
            self.closed += 1

    backend = Backend()
    async with YourMeow(config=config(), backend=backend, owns_backend=True) as agent:
        await agent.run("hello")
    await agent.aclose()
    assert backend.closed == 1
    borrowed = Backend()
    async with YourMeow(config=config(), backend=borrowed):
        pass
    assert borrowed.closed == 0

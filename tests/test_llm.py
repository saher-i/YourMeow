import asyncio
import builtins
from contextlib import aclosing
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from yourmeow import AgentConfig, Message, ModelConfig, ToolDefinition, YourMeow
from yourmeow.backends.litellm import LiteLLMBackend

pytest.importorskip("litellm")
from yourmeow.llm.errors import (
    AuthenticationError,
    InvalidResponseError,
    MalformedToolArgumentsError,
    ProviderUnavailableError,
    RateLimitError,
    RequestTimeoutError,
)
from yourmeow.llm.normalization import normalize
from yourmeow.llm.providers import resolve


def config(provider="lmstudio", **kwargs):
    return AgentConfig(name="Test", model=ModelConfig(provider=provider, name="model", **kwargs))


def test_tool_choice_provenance_matches_sdk_parameters():
    backend = LiteLLMBackend(max_retries=0)
    tools = [ToolDefinition(name="example", description="Example")]
    params = backend._params(config(), [Message(role="user", content="hello")], tools)
    provenance = backend.request_provenance(tools=tools)
    assert "tool_choice" not in params
    assert provenance["tool_choice_supplied"] is False
    assert provenance["provider_effective_tool_choice"] is None
    assert provenance["tools_enabled"] is True


def response(content="ok", calls=None, finish="stop"):
    return {
        "model": "returned",
        "choices": [
            {"message": {"content": content, "tool_calls": calls}, "finish_reason": finish}
        ],
    }


def call(index=0, ident="call", name="lookup", args='{"x":1}'):
    return {"index": index, "id": ident, "function": {"name": name, "arguments": args}}


def chunk(text=None, calls=None, finish=None):
    return {"choices": [{"delta": {"content": text, "tool_calls": calls}, "finish_reason": finish}]}


class Stream:
    def __init__(self, items):
        self.items = iter(items)
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        await asyncio.sleep(0)
        item = next(self.items, None)
        if item is None:
            raise StopAsyncIteration
        if isinstance(item, BaseException):
            raise item
        return item

    async def aclose(self):
        self.closed = True


@pytest.mark.parametrize(
    "provider,prefix",
    [
        ("ollama", "ollama_chat"),
        ("lmstudio", "lm_studio"),
        ("openai", "openai"),
        ("anthropic", "anthropic"),
        ("gemini", "gemini"),
        ("groq", "groq"),
    ],
)
def test_resolution(provider, prefix):
    c = config(provider, api_key="secret", base_url="http://localhost:9999/v1")
    params = resolve(c.model)
    assert params["model"] == prefix + "/model"
    assert params["api_key"] == "secret"
    assert params["api_base"] == "http://localhost:9999/v1"
    assert "secret" not in repr(c)
    assert "secret" not in c.model_dump_json()
    assert "api_key" not in c.model_dump()["model"]


def test_credentials(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(AuthenticationError):
        resolve(config("openai").model)
    assert resolve(config("openai", api_key="one").model)["api_key"] == "one"
    assert resolve(config("openai", api_key="two").model)["api_key"] == "two"
    assert resolve(config("ollama").model)["api_base"] == "http://localhost:11434"
    with pytest.raises(ValidationError):
        config(base_url="http://user:password@localhost/v1")


@pytest.mark.parametrize(
    "content,calls",
    [("text", []), (None, [call()]), ("both", [call(), call(1, "second")]), (None, None)],
)
def test_normalize(content, calls):
    result = normalize(response(content, calls, "new_reason"))
    assert result.content == (content or "")
    assert len(result.tool_calls) == len(calls or [])
    assert result.finish_reason == "new_reason"
    assert result.usage is None


@pytest.mark.parametrize("args", ["{", "[]", "null", '{"x":NaN}'])
def test_invalid_arguments(args):
    with pytest.raises(MalformedToolArgumentsError):
        normalize(response(calls=[call(args=args)]))


def test_invalid_response():
    with pytest.raises(InvalidResponseError):
        normalize({"choices": []})


async def test_public_context_tools(monkeypatch):
    backend = LiteLLMBackend()
    transport = AsyncMock(return_value=response())
    monkeypatch.setattr(backend._llm, "acompletion", transport)

    class Agent(YourMeow):
        def get_tools(self):
            return [ToolDefinition(name="lookup", description="Lookup")]

    agent = Agent(config=config(), backend=backend)
    history = [Message(role="user", content="first"), Message(role="assistant", content="reply")]
    assert (await agent.run("next", history=history)).content == "ok"
    params = transport.call_args.kwargs
    assert [m["content"] for m in params["messages"]][1:] == ["first", "reply", "next"]
    assert params["tools"][0]["function"]["name"] == "lookup"
    assert params["num_retries"] == 0


async def test_stream_interleaved(monkeypatch):
    backend = LiteLLMBackend()
    stream = Stream(
        [
            chunk("a"),
            chunk(calls=[call(0, "ca", "look", '{"x":'), call(1, "other", "second", '{"y":')]),
            chunk(calls=[call(1, "", "", "2}"), call(0, "ll", "up", "1}")]),
            chunk("b", finish="tool_calls"),
            {"choices": [], "usage": {"total_tokens": 8}},
        ]
    )
    monkeypatch.setattr(backend._llm, "acompletion", AsyncMock(return_value=stream))
    events = [e async for e in backend.stream(config=config(), messages=[], tools=[])]
    assert events[0].delta == "a"
    result = events[-1].response
    assert result.content == "ab"
    assert result.tool_calls[0].id == "call"
    assert result.tool_calls[0].name == "lookup"
    assert result.tool_calls[1].arguments == {"y": 2}
    assert result.usage.total_tokens == 8
    assert stream.closed


@pytest.mark.parametrize("partial", [False, True])
async def test_stream_retry_policy(monkeypatch, partial):
    backend = LiteLLMBackend(retry_delay=0)
    broken = Stream(([chunk("partial")] if partial else []) + [ConnectionError("secret")])
    good = Stream([chunk("ok", finish="stop")])
    transport = AsyncMock(side_effect=[broken, good])
    monkeypatch.setattr(backend._llm, "acompletion", transport)
    if partial:
        with pytest.raises(ProviderUnavailableError) as info:
            _ = [e async for e in backend.stream(config=config(), messages=[], tools=[])]
        assert "secret" not in str(info.value)
        assert transport.await_count == 1
    else:
        events = [e async for e in backend.stream(config=config(), messages=[], tools=[])]
        assert events[-1].response.content == "ok"
        assert transport.await_count == 2
    assert broken.closed


async def test_cancel_and_early_close(monkeypatch):
    backend = LiteLLMBackend()
    for items in [[asyncio.CancelledError()], [chunk("a"), chunk("b", finish="stop")]]:
        stream = Stream(items)
        monkeypatch.setattr(backend._llm, "acompletion", AsyncMock(return_value=stream))
        events = backend.stream(config=config(), messages=[], tools=[])
        if isinstance(items[0], BaseException):
            with pytest.raises(asyncio.CancelledError):
                await anext(events)
        else:
            async with aclosing(events):
                assert (await anext(events)).delta == "a"
        assert stream.closed


@pytest.mark.parametrize(
    "error,expected,count",
    [(TimeoutError(), RequestTimeoutError, 2), (ConnectionError(), ProviderUnavailableError, 2)],
)
async def test_retry_bound(monkeypatch, error, expected, count):
    backend = LiteLLMBackend(retry_delay=0)
    transport = AsyncMock(side_effect=error)
    monkeypatch.setattr(backend._llm, "acompletion", transport)
    with pytest.raises(expected):
        await backend.run(config=config(), messages=[], tools=[])
    assert transport.await_count == count


@pytest.mark.parametrize(
    "status,expected,count", [(401, AuthenticationError, 1), (429, RateLimitError, 2)]
)
async def test_status_errors(monkeypatch, status, expected, count):
    backend = LiteLLMBackend(retry_delay=0)

    class Error(Exception):
        status_code = status

    transport = AsyncMock(side_effect=Error("secret"))
    monkeypatch.setattr(backend._llm, "acompletion", transport)
    with pytest.raises(expected) as info:
        await backend.run(config=config(), messages=[], tools=[])
    assert "secret" not in str(info.value)
    assert info.value.__cause__ is None
    assert transport.await_count == count


def test_optional_import(monkeypatch):
    original = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name == "litellm":
            raise ImportError()
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(ImportError, match=r"yourmeow\[llm\]"):
        LiteLLMBackend()


async def test_live_local():
    import os

    if os.environ.get("YOURMEOW_LIVE") != "1":
        pytest.skip("Set YOURMEOW_LIVE=1 and YOURMEOW_MODEL to opt in")
    provider = os.environ.get("YOURMEOW_PROVIDER", "lmstudio")
    model = os.environ["YOURMEOW_MODEL"]
    backend = LiteLLMBackend(max_retries=0)
    agent = YourMeow(
        config=AgentConfig(
            name="Live",
            model=ModelConfig(provider=provider, name=model, max_tokens=80, request_timeout=120),
        ),
        backend=backend,
        owns_backend=True,
    )
    async with agent:
        assert (await agent.run("Say hello briefly.")).content
        events = [e async for e in agent.stream("Say hello briefly.")]
        assert events[-1].type == "completed"


async def test_logging_and_closed_backend(monkeypatch, caplog):
    import logging

    backend = LiteLLMBackend(logger=logging.getLogger("test.connector"))
    monkeypatch.setattr(backend._llm, "acompletion", AsyncMock(return_value=response("private")))
    with caplog.at_level(logging.INFO):
        await backend.run(
            config=config(api_key="sensitive"),
            messages=[Message(role="user", content="private prompt")],
            tools=[],
        )
    metadata = caplog.records[-1].llm_metadata
    assert metadata["agent"] == "Test"
    assert metadata["provider"] == "lmstudio"
    assert "sensitive" not in caplog.text
    assert "private" not in caplog.text
    await backend.aclose()
    with pytest.raises(RuntimeError, match="closed"):
        await backend.run(config=config(), messages=[], tools=[])


async def test_incomplete_and_malformed_stream(monkeypatch):
    backend = LiteLLMBackend()
    for items, expected in [
        ([chunk("partial")], InvalidResponseError),
        ([chunk(calls=[call(args="{")], finish="tool_calls")], MalformedToolArgumentsError),
    ]:
        stream = Stream(items)
        transport = AsyncMock(return_value=stream)
        monkeypatch.setattr(backend._llm, "acompletion", transport)
        with pytest.raises(expected):
            _ = [e async for e in backend.stream(config=config(), messages=[], tools=[])]
        assert stream.closed
        assert transport.await_count == 1

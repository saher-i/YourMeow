import asyncio
import json
import threading

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("langgraph")
pytest.importorskip("jsonschema")
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from yourmeow import (
    AgentConfig,
    AgentResponse,
    MockBackend,
    ModelConfig,
    ToolCallRequest,
    YourMeow,
)
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.studio import Studio
from yourmeow.tools import tool

ORIGIN = {"origin": "http://127.0.0.1:8000"}


@tool
def add(a: float, b: float) -> dict:
    """Add numbers."""
    return {"sum": a + b}


class Agent(YourMeow):
    def get_tools(self):
        return (add,)


def studio_with(backend_factory=MockBackend, secret=None):
    studio = Studio()
    observed = []

    def factory(model):
        observed.append(model)
        return Agent(
            config=AgentConfig(name="Test", model=model),
            backend=backend_factory(),
            runtime=LangGraphRuntime(),
            owns_backend=True,
        )

    studio.register_agent(
        agent_id="test",
        name="Test",
        factory=factory,
        model=ModelConfig(provider="mock", name="echo", api_key=secret),
        description="Generic testing agent",
        examples=("Hello",),
    )
    return studio, observed


def start(ws, agent="test", request="start"):
    ws.send_json({"type": "start_conversation", "request_id": request, "agent_id": agent})
    response = ws.receive_json()
    assert response["type"] == "conversation_created"
    return response["conversation_id"]


def send(ws, cid, message="hello", request="send", **extra):
    ws.send_json(
        {
            "type": "send_message",
            "request_id": request,
            "conversation_id": cid,
            "message": message,
            **extra,
        }
    )


def finish(ws):
    frames = []
    for _ in range(1000):
        frame = ws.receive_json()
        frames.append(frame)
        if frame["type"] in {"run_failed", "run_cancelled", "error"} or frame.get("event", {}).get(
            "type"
        ) in {"run_completed", "run_failed"}:
            return frames
    raise AssertionError("No terminal event")


def test_registry_health_credentials_origin():
    studio, observed = studio_with(secret="secret-value")
    with pytest.raises(ValueError, match="Duplicate"):
        studio.register_agent(
            agent_id="test", factory=lambda _: None, model=ModelConfig(provider="mock", name="echo")
        )
    with TestClient(studio.app) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        result = client.get("/api/agents")
        assert "secret-value" not in result.text and "api_key" not in result.text
        assert result.json()[0]["examples"] == ["Hello"]
        assert client.get("/api/agents/missing").status_code == 404
        assert client.get("/api/agents/test").json()["name"] == "Test"
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect("/ws/chat", headers={"origin": "https://evil.example"}),
        ):
            pass
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/chat"):
            pass
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            cid = start(ws)
            send(ws, cid)
            frames = finish(ws)
            assert frames[-1]["event"]["result"]["status"] == "completed"
            assert "secret-value" not in json.dumps(frames)
            assert observed[0].api_key.get_secret_value() == "secret-value"


def test_protocol_validation_and_isolation():
    studio, _ = studio_with()
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as a,
    ):
        a.send_text("not json")
        assert a.receive_json()["error"] == "invalid_message"
        a.send_json({"type": "start_conversation", "request_id": "x", "agent_id": "missing"})
        assert a.receive_json()["error"] == "unknown_agent"
        cid = start(a)
        send(a, cid, model={"provider": "mock", "name": "x", "api_key": "bad"})
        assert a.receive_json()["error"] == "invalid_message"
        send(
            a,
            cid,
            model={"provider": "mock", "name": "x", "base_url": "http://user:secret@localhost"},
        )
        assert a.receive_json()["error"] == "invalid_model_config"
        send(a, cid, model={"provider": "openai", "name": "x"})
        assert a.receive_json()["error"] == "cloud_confirmation_required"
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as b:
            send(b, cid)
            assert b.receive_json()["error"] == "unknown_conversation"


def test_full_history_multiple_tools_and_settings():
    inputs = []

    class Script(MockBackend):
        count = 0

        async def run(self, *, config, messages, tools):
            inputs.append(list(messages))
            self.count += 1
            if messages[-1].role == "user" and messages[-1].content == "tools":
                return AgentResponse(
                    content="",
                    tool_calls=(
                        ToolCallRequest(id="a", name="add", arguments={"a": 2, "b": 3}),
                        ToolCallRequest(id="b", name="add", arguments={"a": 4, "b": 5}),
                    ),
                )
            return AgentResponse(content="answer")

    studio, observed = studio_with(Script)
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        cid = start(ws)
        send(ws, cid, "tools")
        frames = finish(ws)
        tools = [f["event"] for f in frames if f.get("event", {}).get("type") == "tool_completed"]
        counts = [f["event"]["tool_calls"] for f in frames if f.get("event")]
        assert counts == sorted(counts)
        assert [e["tool_call_id"] for e in tools] == ["a", "b"]
        assert [e["tool_result"]["output"] for e in tools] == [{"sum": 5}, {"sum": 9}]
        requested = next(
            f["event"] for f in frames if f.get("event", {}).get("type") == "tool_requested"
        )
        assert requested["tool_call"]["arguments"] == {"a": 2, "b": 3}
        send(ws, cid, "follow-up", request="follow", model={"provider": "mock", "name": "changed"})
        finish(ws)
        assert [m.role for m in inputs[-1]] == [
            "system",
            "user",
            "assistant",
            "tool",
            "tool",
            "assistant",
            "user",
        ]
        assert inputs[-1][3].tool_call_id == "a" and inputs[-1][4].tool_call_id == "b"
        assert observed[-1].name == "changed"
        fresh = start(ws, request="fresh")
        send(ws, fresh, request="new")
        finish(ws)
        assert [m.role for m in inputs[-1]] == ["system", "user"]


def test_cancel_duplicate_disconnect_cleanup():
    entered = threading.Event()
    closed = threading.Event()
    cancelled = threading.Event()

    class Slow(MockBackend):
        async def stream(self, **kwargs):
            try:
                entered.set()
                await asyncio.sleep(20)
                yield
            finally:
                cancelled.set()

        async def aclose(self):
            closed.set()

    studio, _ = studio_with(Slow)
    with TestClient(studio.app) as client:
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            cid = start(ws)
            send(ws, cid)
            frame = ws.receive_json()
            rid = frame["run_id"]
            assert frame["event"]["type"] == "run_started"
            assert entered.wait(2)
            send(ws, cid, request="duplicate")
            while True:
                frame = ws.receive_json()
                if frame["type"] == "error":
                    break
            assert frame["error"] == "run_active"
            ws.send_json(
                {"type": "cancel_run", "request_id": "stop", "conversation_id": cid, "run_id": rid}
            )
            assert finish(ws)[-1]["type"] == "run_cancelled"
            assert closed.wait(2) and cancelled.wait(2)
            ws.send_json(
                {"type": "cancel_run", "request_id": "stale", "conversation_id": cid, "run_id": rid}
            )
            assert ws.receive_json()["error"] == "stale_run"
        closed.clear()
        cancelled.clear()
        entered.clear()
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            cid = start(ws)
            send(ws, cid)
            assert entered.wait(2)
        assert closed.wait(2) and cancelled.wait(2)
    assert not studio._tasks


def test_factory_error_is_sanitized():
    studio = Studio()

    def broken(model):
        raise RuntimeError("api-key=secret raw payload")

    studio.register_agent(
        agent_id="broken", factory=broken, model=ModelConfig(provider="mock", name="x")
    )
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        cid = start(ws, "broken")
        send(ws, cid)
        result = finish(ws)[-1]
        assert result["error"] == "execution_failed"
        assert "secret" not in json.dumps(result)


def test_binary_validation_and_changed_endpoint_drops_registered_secret():
    studio, observed = studio_with(secret="server-owned")
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        ws.send_bytes(b"invalid")
        assert ws.receive_json()["error"] == "invalid_message"
        cid = start(ws)
        send(
            ws,
            cid,
            model={"provider": "mock", "name": "new", "base_url": "http://localhost:9999/v1"},
        )
        finish(ws)
        assert observed[-1].api_key is None


def test_cancelled_turn_is_not_added_to_future_history():
    entered = threading.Event()
    seen = []

    class Backend(MockBackend):
        async def run(self, *, config, messages, tools):
            seen.append(list(messages))
            if messages[-1].content == "slow":
                entered.set()
                await asyncio.sleep(20)
            return AgentResponse(content="done")

    studio, _ = studio_with(Backend)
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        cid = start(ws)
        send(ws, cid, "slow")
        first = ws.receive_json()
        assert entered.wait(2)
        ws.send_json(
            {
                "type": "cancel_run",
                "request_id": "cancel",
                "conversation_id": cid,
                "run_id": first["run_id"],
            }
        )
        assert finish(ws)[-1]["type"] == "run_cancelled"
        send(ws, cid, "next", request="next")
        finish(ws)
        assert [m.content for m in seen[-1] if m.role == "user"] == ["next"]


def test_empty_budget_response_is_a_visible_failed_turn():
    class Exhausted(MockBackend):
        async def run(self, **kwargs):
            return AgentResponse(content="", finish_reason="length")

    studio, _ = studio_with(Exhausted)
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        cid = start(ws)
        send(ws, cid)
        frames = finish(ws)
        assert frames[-1]["event"]["type"] == "run_failed"
        assert frames[-1]["event"]["error"] == "output_budget_exhausted"
        assert not any(f.get("event", {}).get("type") == "final_response" for f in frames)

"""Persistent API and WebSocket restoration across application instances."""

import asyncio
import json
from uuid import uuid4

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("langgraph")
pytest.importorskip("aiosqlite")
from fastapi.testclient import TestClient

from tests.test_runtime import Script, call
from tests.test_studio import ORIGIN, Agent, finish, send
from yourmeow import AgentConfig, AgentResponse, MockBackend, ModelConfig
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.sessions import SessionService
from yourmeow.sessions.sqlite import SQLiteRepository
from yourmeow.studio import Studio


def make(path, backend_factory=MockBackend):
    studio = Studio(sessions=SessionService(SQLiteRepository(path)))
    studio.register_agent(
        agent_id="example",
        name="Example",
        model=ModelConfig(provider="mock", name="echo"),
        factory=lambda model: Agent(
            config=AgentConfig(name="Example", model=model),
            backend=backend_factory(),
            runtime=LangGraphRuntime(),
            owns_backend=True,
        ),
    )
    return studio


def test_rest_ws_reopen_export_delete_and_origin(tmp_path):
    path = tmp_path / "sessions.sqlite3"
    with TestClient(
        make(
            path,
            lambda: Script(
                [
                    AgentResponse(content="", tool_calls=(call("same"), call("other"))),
                    AgentResponse(content="actual tool answer"),
                ]
            ),
        ).app
    ) as client:
        assert (
            client.post(
                "/api/sessions",
                json={"agent_id": "example", "recording_mode": "full"},
                headers={"origin": "https://evil.example"},
            ).status_code
            == 403
        )
        created = client.post(
            "/api/sessions", json={"agent_id": "example", "recording_mode": "full"}
        ).json()
        sid = created["id"]
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            ws.send_json({"type": "attach_session", "request_id": "attach", "conversation_id": sid})
            assert ws.receive_json()["conversation_id"] == sid
            send(ws, sid, "two tools")
            frames = finish(ws)
            assert frames[-1]["event"]["type"] == "run_completed"
            rid = frames[-1]["run_id"]
            # Private observer inputs/prompts never leak through ordinary live event frames.
            assert all("model_input" not in f.get("event", {}) for f in frames)
        data = client.get(f"/api/sessions/{sid}").json()
        assert data["runs"][0]["turn"]["final_response"]["content"] == "actual tool answer"
        assert sum(e["type"] == "tool_completed" for e in data["runs"][0]["events"]) == 2
        assert (
            client.patch(f"/api/sessions/{sid}", json={"title": "Saved example"}).json()["title"]
            == "Saved example"
        )
        assert (
            client.get("/api/sessions?limit=1&agent_id=example").json()["items"][0]["title"]
            == "Saved example"
        )
        assert client.get("/api/sessions?limit=0").status_code == 422
        assert client.get("/api/sessions/not-an-id").status_code == 422
        assert client.get(f"/api/sessions/{uuid4()}").status_code == 404
        assert client.get(f"/api/runs/{rid}/events").json()[0]["sequence"] == 1
        assert len(client.get(f"/api/sessions/{sid}/export?format=jsonl").text.splitlines()) == 2
    # New server/service/SQLite connection, same durable data.
    with TestClient(make(path).app) as client:
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            ws.send_json({"type": "attach_session", "request_id": "reopen", "conversation_id": sid})
            assert ws.receive_json()["type"] == "conversation_created"
            send(ws, sid, "followup")
            assert finish(ws)[-1]["event"]["type"] == "run_completed"
        assert len(client.get(f"/api/sessions/{sid}/turns").json()) == 2
        assert client.get(f"/api/runs/{rid}").json()["run"]["status"] == "completed"
        assert client.delete(f"/api/sessions/{sid}").status_code == 204
        assert client.get(f"/api/runs/{rid}").status_code == 404
        assert client.get("/api/sessions").json()["items"] == []


def test_metadata_temporary_and_disconnect(tmp_path):
    path = tmp_path / "sessions.sqlite3"

    class Slow(MockBackend):
        async def run(self, **kwargs):
            await asyncio.sleep(30)

    with TestClient(make(path, Slow).app) as client:
        for mode in ("off", "metadata", "full"):
            with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
                ws.send_json(
                    {
                        "type": "start_conversation",
                        "request_id": "start",
                        "agent_id": "example",
                        "recording_mode": mode,
                    }
                )
                sid = ws.receive_json()["conversation_id"]
                send(ws, sid, "secret transcript")
                while ws.receive_json().get("event", {}).get("type") != "model_started":
                    pass
            if mode != "off":
                data = client.get(f"/api/sessions/{sid}/export").json()
                assert data["runs"][0]["run"]["status"] == "cancelled"
                assert ("secret transcript" in json.dumps(data)) == (mode == "full")
            else:
                assert client.get(f"/api/sessions/{sid}").status_code == 404
        assert len(client.get("/api/sessions").json()["items"]) == 2


def test_two_connections_conflict_and_stale_cancellation(tmp_path):
    class Slow(MockBackend):
        async def run(self, **kwargs):
            await asyncio.sleep(30)

    with TestClient(make(tmp_path / "sessions.sqlite3", Slow).app) as client:
        sid = client.post(
            "/api/sessions", json={"agent_id": "example", "recording_mode": "full"}
        ).json()["id"]
        with (
            client.websocket_connect("/ws/chat", headers=ORIGIN) as a,
            client.websocket_connect("/ws/chat", headers=ORIGIN) as b,
        ):
            for ws in (a, b):
                ws.send_json(
                    {"type": "attach_session", "request_id": "attach", "conversation_id": sid}
                )
                assert ws.receive_json()["type"] == "conversation_created"
            send(a, sid)
            while (frame := a.receive_json()).get("event", {}).get("type") != "model_started":
                pass
            send(b, sid)
            assert finish(b)[-1]["type"] == "run_failed"
            assert client.delete(f"/api/sessions/{sid}").status_code == 409
            b.send_json(
                {
                    "type": "cancel_run",
                    "request_id": "bad",
                    "conversation_id": sid,
                    "run_id": frame["run_id"],
                }
            )
            assert b.receive_json()["error"] == "stale_run"
            a.send_json(
                {
                    "type": "cancel_run",
                    "request_id": "stop",
                    "conversation_id": sid,
                    "run_id": frame["run_id"],
                }
            )
            assert finish(a)[-1]["type"] == "run_cancelled"

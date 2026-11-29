"""Generic consumer extension tests: deliberately no negotiation/consumer imports."""

import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("aiosqlite")
pytest.importorskip("langgraph")
from fastapi.testclient import TestClient

from tests.test_studio import ORIGIN, send
from yourmeow import AgentConfig, MockBackend, ModelConfig, YourMeow
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.sessions import SessionService
from yourmeow.sessions.sqlite import SQLiteRepository
from yourmeow.studio import Studio


class Notebook(YourMeow):
    def set_session_state(self, state):
        self.application = state

    def get_session_state(self):
        return getattr(self, "application", None)


class Extension:
    def modes(self):
        return [{"id": "default", "label": "Default"}, {"id": "work", "label": "Work"}]

    def initialize(self, mode=None, setup=None):
        return {
            "mode": mode or "default",
            "state": {"ready": False, "private_note": "private-value"},
        }

    def apply(self, state, action, payload):
        if action != "ready":
            raise ValueError("Unknown control")
        return {**state, "state": {**state["state"], "ready": True}}

    def bind(self, agent, state):
        agent.set_session_state(state)

    def view(self, state):
        return {
            "mode": state.get("mode", "default"),
            "can_send": state.get("mode") != "work" or state.get("state", {}).get("ready", False),
            "status": "active" if state.get("state", {}).get("ready") else "setup",
        }


def studio(tmp_path):
    app = Studio(sessions=SessionService(SQLiteRepository(tmp_path / "data.sqlite3")))
    model = ModelConfig(provider="mock", name="echo")
    app.register_agent(
        agent_id="notebook",
        model=model,
        factory=lambda model: Notebook(
            config=AgentConfig(name="Notebook", model=model),
            backend=MockBackend(),
            runtime=LangGraphRuntime(),
        ),
        interaction=Extension(),
    )
    return app


@pytest.mark.parametrize("mode", ["off", "metadata", "full"])
def test_generic_setup_control_recording_and_restore(mode, tmp_path):
    app = studio(tmp_path)
    with TestClient(app.app) as client, client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
        assert client.get("/api/agents").json()[0]["modes"][1]["label"] == "Work"
        ws.send_json(
            {
                "type": "start_conversation",
                "request_id": "new",
                "agent_id": "notebook",
                "mode": "work",
                "recording_mode": mode,
            }
        )
        frame = ws.receive_json()
        cid = frame["conversation_id"]
        assert frame["interaction"]["can_send"] is False
        ws.send_json(
            {
                "type": "interaction_action",
                "request_id": "control",
                "conversation_id": cid,
                "action": "ready",
            }
        )
        assert ws.receive_json()["interaction"]["can_send"] is True
        send(ws, cid)
        while True:
            frame = ws.receive_json()
            assert frame["type"] not in ("error", "run_failed")
            if frame.get("event", {}).get("type") == "run_completed":
                break
        assert frame["interaction"]["status"] == "active"
        if mode == "off":
            assert client.get("/api/sessions").json()["items"] == []
        else:
            saved = client.get(f"/api/sessions/{cid}").json()
            assert ("private-value" in json.dumps(saved)) == (mode == "full")
            if mode == "full":
                assert saved["interaction"]["can_send"] is True


def test_controls_on_unknown_session_and_invalid_mode_command(tmp_path):
    app = studio(tmp_path)
    with TestClient(app.app) as client, client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
        ws.send_json(
            {
                "type": "interaction_action",
                "conversation_id": "missing",
                "request_id": "x",
                "action": "ready",
            }
        )
        assert ws.receive_json()["error"] == "unknown_conversation"


async def test_metadata_updates_lock_and_redact_before_storage(tmp_path):
    from yourmeow.sessions import RecordingPolicy, SessionBusy

    service = SessionService(SQLiteRepository(tmp_path / "data.sqlite3"))
    handle = await service.create(
        "test", "Test", policy=RecordingPolicy(mode="full", patterns=("sensitive",))
    )
    await service.update_metadata(
        handle, lambda _: {"interaction": {"mode": "work", "private": "sensitive"}}
    )
    saved = await service.repository.get("sessions", handle.session.id)
    assert saved.metadata["interaction"]["private"] == "[REDACTED]" and not saved.restorable
    service.active.add(handle.session.id)
    with pytest.raises(SessionBusy):
        await service.update_metadata(handle, lambda _: {})
    service.active.clear()
    await service.aclose()


def test_invalid_mode_does_not_create_orphan_recorded_session(tmp_path):
    app = studio(tmp_path)
    with TestClient(app.app) as client, client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
        ws.send_json(
            {
                "type": "start_conversation",
                "request_id": "invalid",
                "agent_id": "notebook",
                "mode": "unknown",
                "recording_mode": "full",
            }
        )
        assert ws.receive_json()["type"] == "error"
        assert client.get("/api/sessions").json()["items"] == []

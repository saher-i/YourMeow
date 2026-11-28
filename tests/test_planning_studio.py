"""Generic Studio planning transport uses real graph and session recorder."""

import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("langgraph")
pytest.importorskip("aiosqlite")
from fastapi.testclient import TestClient

from tests.test_planning import decision, setup
from tests.test_studio import ORIGIN, send, start
from yourmeow.sessions import SessionService
from yourmeow.sessions.sqlite import SQLiteRepository
from yourmeow.studio import Studio


@pytest.mark.parametrize("recording", ["off", "metadata", "full"])
def test_studio_planner_configuration_and_trace_privacy(tmp_path, recording):
    agent, planner, executor = setup(plans=[decision("on", complex=True)])
    studio = Studio(sessions=SessionService(SQLiteRepository(tmp_path / "session.sqlite3")))
    studio.register_agent(
        agent_id="notebook",
        factory=lambda model: agent,
        model=agent.config.model,
        planning=agent.runtime.planning,
    )
    with TestClient(studio.app) as client:
        public = client.get("/api/agents").json()[0]
        assert public["planning"]["reasoning_mode"] == "adaptive"
        assert "api_key" not in json.dumps(public)
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            ws.send_json(
                {
                    "type": "start_conversation",
                    "request_id": "s",
                    "agent_id": "notebook",
                    "recording_mode": recording,
                }
            )
            cid = ws.receive_json()["conversation_id"]
            override = public["planning"]
            override["reasoning_mode"] = "off"
            override["model"]["name"] = "independent-planner"
            send(ws, cid, planning=override)
            events = []
            while True:
                row = ws.receive_json()
                events.append(row)
                if (
                    row.get("event", {}).get("type") in ("run_completed", "run_failed")
                    or row["type"] == "run_failed"
                ):
                    break
            assert events[-1]["event"]["type"] == "run_completed"
            completed = next(
                row["event"]["planning"]
                for row in events
                if row.get("event", {}).get("type") == "planner_completed"
            )
            assert completed["applied_thinking"] == "off"
            assert completed["model"] == "independent-planner"
            assert (completed.get("decision") is None) == (recording == "metadata")
            assert not any("model_input" in e.get("event", {}) for e in events)
            assert len(planner.requests) == len(executor.requests) == 1
            run_id = events[-1]["run_id"]
            if recording != "off":
                saved = client.get(f"/api/runs/{run_id}").json()
                assert saved["run"]["planning"]["model"] == "independent-planner"
                assert (saved["run"]["planning"].get("decision") is None) == (
                    recording == "metadata"
                )
                assert saved["run"]["model_config_snapshot"]["inference"]["thinking"] == "off"
                assert len(planner.requests) == len(executor.requests) == 1


def test_unconfigured_planning_and_disabled_adaptive_are_rejected():
    from tests.test_studio import studio_with

    studio, _ = studio_with()
    agent, _, _ = setup()
    options = agent.runtime.planning.model_dump(mode="json")
    options["model"].pop("request_timeout", None)
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        cid = start(ws)
        send(ws, cid, planning=options)
        assert ws.receive_json()["error"] == "planning_not_configured"
    options["enabled"] = False
    from pydantic import ValidationError

    from yourmeow.studio.protocol import PublicPlanning

    with pytest.raises(ValidationError):
        PublicPlanning.model_validate(options).validated()


def test_studio_records_adaptive_failure_fallback_on(tmp_path):
    from yourmeow import AgentResponse

    agent, planner, executor = setup(plans=[AgentResponse(content="invalid")])
    studio = Studio(sessions=SessionService(SQLiteRepository(tmp_path / "fallback.sqlite3")))
    studio.register_agent(
        agent_id="notebook",
        factory=lambda model: agent,
        model=agent.config.model,
        planning=agent.runtime.planning,
    )
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        ws.send_json(
            {
                "type": "start_conversation",
                "request_id": "s",
                "agent_id": "notebook",
                "recording_mode": "full",
            }
        )
        cid = ws.receive_json()["conversation_id"]
        send(ws, cid)
        planning = None
        while True:
            row = ws.receive_json()
            assert row["type"] != "error"
            if row.get("event", {}).get("type") == "planner_completed":
                planning = row["event"]["planning"]
                assert "output_text" not in planning
            if row.get("event", {}).get("type") == "run_completed":
                saved = client.get(f"/api/runs/{row['run_id']}").json()
                assert saved["run"]["planning"]["applied_thinking"] == "on"
                assert saved["run"]["planning"]["output_text"] == "invalid"
                break
        assert planning["fallback_reason"] == "invalid_planner_output"
        assert planning["applied_thinking"] == "on"
        assert len(planner.requests) == len(executor.requests) == 1


def test_planner_key_is_redacted_from_live_structured_decision():
    from pydantic import SecretStr

    secret = "opaque-planner-credential-value"
    reply = decision().model_copy(
        update={"content": decision().content.replace("Simple request.", secret)}
    )
    agent, _, _ = setup(plans=[reply])
    options = agent.runtime.planning.model_copy(
        update={
            "model": agent.runtime.planning.model.model_copy(update={"api_key": SecretStr(secret)})
        }
    )
    agent.runtime = agent.runtime.with_planning(options)
    studio = Studio()
    studio.register_agent(
        agent_id="notebook", factory=lambda model: agent, model=agent.config.model, planning=options
    )
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        cid = start(ws, agent="notebook")
        send(ws, cid)
        while True:
            row = ws.receive_json()
            assert secret not in json.dumps(row)
            if row.get("event", {}).get("type") == "planner_completed":
                assert row["event"]["planning"]["decision"]["justification"] == "[REDACTED]"
            if row.get("event", {}).get("type") == "run_completed":
                break


def test_public_planner_presets_are_generic_and_credential_free():
    from yourmeow import ModelConfig

    agent, _, _ = setup()
    models = (
        ModelConfig(provider="mock", name="first", api_key="never-expose-preset-key"),
        ModelConfig(provider="mock", name="second"),
    )
    studio = Studio()
    studio.register_agent(
        agent_id="notebook",
        factory=lambda model: agent,
        model=agent.config.model,
        planning=agent.runtime.planning,
        planner_models=models,
    )
    with TestClient(studio.app) as client:
        row = client.get("/api/agents").json()[0]
        assert [m["name"] for m in row["planner_models"]] == ["first", "second"]
        assert "never-expose-preset-key" not in json.dumps(row)
        assert "api_key" not in row["planner_models"][0]

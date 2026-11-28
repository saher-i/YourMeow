"""Reasoning Router transport and persisted traces with PlanCat independently disabled."""

import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("aiosqlite")
pytest.importorskip("langgraph")
from fastapi.testclient import TestClient
from pydantic import SecretStr

from tests.test_reasoning_router import routed
from tests.test_studio import ORIGIN, send, start
from yourmeow import AgentResponse
from yourmeow.sessions import SessionService
from yourmeow.sessions.sqlite import SQLiteRepository
from yourmeow.studio import Studio


@pytest.mark.parametrize("mode", ["off", "metadata", "full"])
def test_router_works_and_records_without_plancat(mode, tmp_path):
    agent, router, planner, executor = routed(False)
    studio = Studio(sessions=SessionService(SQLiteRepository(tmp_path / "router.sqlite3")))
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
        info = client.get("/api/agents").json()[0]
        assert not info["planning"]["enabled"] and info["planning"]["router"]["enabled"]
        assert "request_timeout" not in info["planning"]["router"]["model"]
        ws.send_json(
            {
                "type": "start_conversation",
                "request_id": "s",
                "agent_id": "notebook",
                "recording_mode": mode,
            }
        )
        cid = ws.receive_json()["conversation_id"]
        send(ws, cid)
        frames = []
        while True:
            row = ws.receive_json()
            frames.append(row)
            assert row["type"] != "error"
            if row.get("event", {}).get("type") == "run_completed":
                break
        types = [f.get("event", {}).get("type") for f in frames]
        assert types.count("router_started") == types.count("router_completed") == 1
        assert "planner_started" not in types
        final = frames[-1]["event"]
        assert len(router.requests) == len(executor.requests) == 1 and not planner.requests
        assert "output_text" not in json.dumps(frames)
        if mode != "off":
            saved = client.get(f"/api/runs/{frames[-1]['run_id']}").json()
            trace = saved["run"]["planning"]
            assert trace["router"]["decision"]["requires_thinking"] is False
            assert trace["applied_thinking"] == "off" and trace["status"] == "disabled"
            assert ("output_text" in trace["router"]) == (mode == "full")
            assert (
                not saved["model_invocations"][0]["messages"]
                if mode == "metadata"
                else saved["model_invocations"][0]["messages"]
            )
        assert final["result"]["status"] == "completed"


def test_router_credentials_never_enter_transport_or_storage(tmp_path):
    key = "private-router-token-value"
    agent, _, planner, _ = routed(response=AgentResponse(content=key))
    opts = agent.runtime.planning
    opts = opts.model_copy(
        update={
            "router": opts.router.model_copy(
                update={"model": opts.router.model.model_copy(update={"api_key": SecretStr(key)})}
            )
        }
    )
    agent.runtime = agent.runtime.with_planning(opts)
    studio = Studio(sessions=SessionService(SQLiteRepository(tmp_path / "secret.sqlite3")))
    studio.register_agent(
        agent_id="notebook", factory=lambda model: agent, model=agent.config.model, planning=opts
    )
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        assert key not in json.dumps(client.get("/api/agents").json())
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
        while True:
            row = ws.receive_json()
            assert key not in json.dumps(row)
            if row.get("event", {}).get("type") == "run_completed":
                break
        saved = client.get(f"/api/runs/{row['run_id']}").json()
        assert key not in json.dumps(saved)
        assert saved["run"]["planning"]["router"]["output_text"] == "[REDACTED]"
        assert saved["run"]["planning"]["applied_thinking"] == "on" and not planner.requests


def test_explicit_override_skips_unused_cloud_router_without_cloud_permission():
    agent, router, planner, executor = routed(mode="off")
    opts = agent.runtime.planning
    opts = opts.model_copy(
        update={
            "router": opts.router.model_copy(
                update={
                    "model": opts.router.model.model_copy(
                        update={"provider": "openai", "name": "unused-cloud-router"}
                    )
                }
            )
        }
    )
    agent.runtime = agent.runtime.with_planning(opts)
    studio = Studio()
    studio.register_agent(
        agent_id="notebook", factory=lambda model: agent, model=agent.config.model, planning=opts
    )
    with (
        TestClient(studio.app) as client,
        client.websocket_connect("/ws/chat", headers=ORIGIN) as ws,
    ):
        cid = start(ws, agent="notebook")
        send(ws, cid)
        while True:
            row = ws.receive_json()
            assert row["type"] != "error"
            if row.get("event", {}).get("type") == "run_completed":
                break
        assert not router.requests and not planner.requests and len(executor.requests) == 1

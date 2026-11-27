"""Read-only existing run API, safe provenance and exact tool correlations."""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("aiosqlite")
pytest.importorskip("langgraph")
from fastapi.testclient import TestClient

from tests.test_runtime import Script, call
from tests.test_studio import ORIGIN, finish, send
from tests.test_studio_sessions import make
from yourmeow import AgentResponse
from yourmeow.sessions.models import ModelInvocation


@pytest.mark.parametrize("mode", ["full", "metadata"])
def test_read_only_inputs_outputs_reused_ids_and_privacy(tmp_path, mode):
    backends = []

    class Instrumented(Script):
        def request_provenance(self, *, tools):
            return {
                "boundary": "custom_backend",
                "tools_enabled": bool(tools),
                "tool_choice_supplied": False,
                "tool_choice": None,
            }

    def factory():
        backend = Instrumented(
            [
                AgentResponse(content="first", tool_calls=(call("reused"), call("other"))),
                AgentResponse(content="second", tool_calls=(call("reused"),)),
                AgentResponse(content="finished"),
            ]
        )
        backends.append(backend)
        return backend

    with TestClient(make(tmp_path / "inspect.sqlite3", factory).app) as client:
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            ws.send_json(
                {
                    "type": "start_conversation",
                    "request_id": "start",
                    "agent_id": "example",
                    "recording_mode": mode,
                }
            )
            created = ws.receive_json()
            send(ws, created["conversation_id"], "inspect this synthetic request")
            frames = finish(ws)
            run_id = frames[-1]["run_id"]
            assert all("request_provenance" not in f.get("event", {}) for f in frames)
        data = client.get(f"/api/runs/{run_id}").json()
        invocations = data["model_invocations"]
        assert [i["sequence"] for i in invocations] == [1, 2, 3]
        assert all(i["request_provenance"]["tool_choice_supplied"] is False for i in invocations)
        tools = data["tool_executions"]
        assert len({t["id"] for t in tools}) == 3
        assert tools[0]["tool_call_id"] == tools[2]["tool_call_id"] == "reused"
        assert tools[0]["invocation_id"] == invocations[0]["id"]
        assert tools[2]["invocation_id"] == invocations[1]["id"]
        if mode == "full":
            assert invocations[0]["response"]["content"] == "first"
            assert [m["role"] for m in invocations[1]["messages"]][-3:] == [
                "assistant",
                "tool",
                "tool",
            ]
            assert invocations[2]["messages"][-1]["tool_call_id"] == "reused"
        else:
            assert all(
                i["messages"] is None and i["response"] is None and i["tool_definitions"] is None
                for i in invocations
            )
            assert all(t["arguments"] is None and t["result"] is None for t in tools)
        count = len(backends[0].inputs)
        assert client.get(f"/api/runs/{run_id}").json() == data
        assert len(backends[0].inputs) == count == 3


def test_old_invocation_has_unknown_provenance():
    invocation = ModelInvocation(run_id="older", sequence=1, provider="mock", requested_model="old")
    assert invocation.request_provenance is None


def test_parameter_annotations_survive_tool_schema():
    from typing import Annotated

    from pydantic import Field

    from yourmeow import ToolCallRequest
    from yourmeow.tools import ToolExecutor, ToolRegistry, tool

    @tool
    def example(amount: Annotated[float, Field(description="An established amount.")]) -> float:
        return amount

    schema = example.definition.input_schema
    assert schema["properties"]["amount"]["description"] == "An established amount."
    assert "default" not in schema["properties"]["amount"]
    executor = ToolExecutor(ToolRegistry([example]))
    assert (
        executor.validate(ToolCallRequest(id="zero", name="example", arguments={"amount": 0}))[1]
        is None
    )
    assert (
        executor.validate(ToolCallRequest(id="string", name="example", arguments={"amount": "0"}))[
            1
        ]
        == "invalid_arguments"
    )


@pytest.mark.parametrize("failure", [True, False])
def test_failed_model_and_limit_blocked_proposals_are_inspectable(tmp_path, failure):
    class Backend(Script):
        async def run(self, **kwargs):
            if failure:
                raise ConnectionError("private credentials must not be exposed")
            return await super().run(**kwargs)

    with TestClient(
        make(
            tmp_path / "terminal.sqlite3",
            lambda: Backend(
                [
                    AgentResponse(
                        content="proposals", tool_calls=tuple(call(str(i)) for i in range(6))
                    )
                ]
            ),
        ).app
    ) as client:
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            ws.send_json(
                {
                    "type": "start_conversation",
                    "request_id": "start",
                    "agent_id": "example",
                    "recording_mode": "full",
                }
            )
            created = ws.receive_json()
            send(ws, created["conversation_id"], "go")
            frames = finish(ws)
            data = client.get(f"/api/runs/{frames[-1]['run_id']}").json()
        assert data["run"]["status"] == ("failed" if failure else "limit_exceeded")
        assert data["model_invocations"][0]["status"] == ("failed" if failure else "completed")
        assert data["tool_executions"] == []
        assert "private credentials" not in str(data)
        assert data["model_invocations"][0]["usage"] is None
        if not failure:
            assert len(data["model_invocations"][0]["response"]["tool_calls"]) == 6

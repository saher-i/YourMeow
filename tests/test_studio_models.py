"""Discovery is metadata-only; normal invocation settings/context/recording stay explicit."""

from unittest.mock import AsyncMock

import pytest

pytest.importorskip("fastapi")
import httpx
from fastapi.testclient import TestClient

from yourmeow import AgentConfig, ModelConfig, YourMeow
from yourmeow.studio import Studio


def setup(monkeypatch, handler):
    original = httpx.AsyncClient
    clients = []

    def client(**options):
        clients.append(options)
        return original(**options, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "AsyncClient", client)
    studio = Studio()
    studio.register_agent(
        agent_id="agent",
        model=ModelConfig(provider="lmstudio", name="original", api_key="server-secret"),
        factory=lambda _: pytest.fail("Listing models must not construct an agent or run tools"),
    )
    return studio, clients


def test_discovery_defaults_custom_endpoints_and_credential_isolation(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "liquid/lfm2.5-1.2b"},
                    {"id": "qwen/qwen3.5-9b"},
                    {"id": "qwen/qwen3.5-9b"},
                ],
                "api_key": "never-return-this-field",
            },
        )

    studio, clients = setup(monkeypatch, handler)
    with TestClient(studio.app) as client:
        result = client.post("/api/agents/agent/models", json={"provider": "lmstudio"})
        assert result.status_code == 200
        assert result.json()["models"] == ["liquid/lfm2.5-1.2b", "qwen/qwen3.5-9b"]
        assert str(requests[0].url) == "http://localhost:1234/v1/models"
        assert requests[0].headers["authorization"] == "Bearer server-secret"
        assert "secret" not in result.text and "never-return-this-field" not in result.text
        assert (
            client.post(
                "/api/agents/agent/models",
                json={"provider": "lm_studio", "base_url": "http://127.0.0.1:4321/proxy/v1/"},
            ).status_code
            == 200
        )
        assert str(requests[1].url) == "http://127.0.0.1:4321/proxy/v1/models"
        assert "authorization" not in requests[1].headers
        assert clients[0]["follow_redirects"] is False and clients[0]["trust_env"] is False
        assert (
            client.post("/api/agents/missing/models", json={"provider": "lmstudio"}).status_code
            == 404
        )
        assert (
            client.post("/api/agents/agent/models", json={"provider": "openai"}).status_code == 422
        )
        assert (
            client.post(
                "/api/agents/agent/models", json={"provider": "lmstudio", "api_key": "forbidden"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/agents/agent/models",
                json={"provider": "lmstudio", "base_url": "http://user:secret@localhost:1234/v1"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/agents/agent/models",
                json={"provider": "lmstudio"},
                headers={"origin": "https://evil.example"},
            ).status_code
            == 403
        )


@pytest.mark.parametrize(
    "kind,status",
    [("offline", 503), ("auth", 502), ("redirect", 502), ("invalid", 502), ("empty", 200)],
)
def test_discovery_errors_are_actionable_and_sanitized(monkeypatch, kind, status):
    def handler(request):
        if kind == "offline":
            raise httpx.ConnectError("server-secret confidential details", request=request)
        if kind == "invalid":
            return httpx.Response(200, json={"data": [{"id": None}], "secret": "private"})
        if kind == "empty":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(401 if kind == "auth" else 302, text="server-secret private")

    studio, _ = setup(monkeypatch, handler)
    with TestClient(studio.app) as client:
        result = client.post("/api/agents/agent/models", json={"provider": "lmstudio"})
        assert result.status_code == status
        assert "server-secret" not in result.text and "confidential" not in result.text
        if status != 200:
            assert "LM Studio" in result.json()["detail"]


def test_switching_models_preserves_history_and_records_each_actual_model(tmp_path, monkeypatch):
    pytest.importorskip("langgraph")
    pytest.importorskip("aiosqlite")
    pytest.importorskip("litellm")
    from tests.test_studio import ORIGIN, finish, send
    from yourmeow.backends.litellm import LiteLLMBackend
    from yourmeow.runtime.graph import LangGraphRuntime
    from yourmeow.sessions import SessionService
    from yourmeow.sessions.sqlite import SQLiteRepository

    calls = []

    async def complete(**params):
        calls.append(params)
        if params.get("stream"):

            async def chunks():
                yield {
                    "model": f"reported-{params['model']}",
                    "choices": [
                        {
                            "delta": {"content": "first" if len(calls) == 1 else "remembered"},
                            "finish_reason": "stop",
                        }
                    ],
                }

            return chunks()
        return {
            "model": f"reported-{params['model']}",
            "choices": [
                {
                    "message": {"content": "first" if len(calls) == 1 else "remembered"},
                    "finish_reason": "stop",
                }
            ],
        }

    connector = LiteLLMBackend(max_retries=0)
    monkeypatch.setattr(connector._llm, "acompletion", AsyncMock(side_effect=complete))
    studio = Studio(sessions=SessionService(SQLiteRepository(tmp_path / "models.sqlite3")))
    studio.register_agent(
        agent_id="agent",
        model=ModelConfig(provider="lmstudio", name="first"),
        factory=lambda model: YourMeow(
            config=AgentConfig(name="Generic", model=model),
            backend=connector,
            runtime=LangGraphRuntime(),
        ),
    )
    with TestClient(studio.app) as client:
        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            ws.send_json(
                {
                    "type": "start_conversation",
                    "request_id": "start",
                    "agent_id": "agent",
                    "recording_mode": "full",
                }
            )
            cid = ws.receive_json()["conversation_id"]
            send(
                ws,
                cid,
                "My original context.",
                request="one",
                model={"provider": "lmstudio", "name": "first"},
            )
            one = finish(ws)[-1]["run_id"]
            send(
                ws,
                cid,
                "Remember it.",
                request="two",
                model={"provider": "lmstudio", "name": "second"},
            )
            two = finish(ws)[-1]["run_id"]
        assert calls[0]["model"] == "lm_studio/first" and calls[1]["model"] == "lm_studio/second"
        assert [m["content"] for m in calls[1]["messages"]][-3:] == [
            "My original context.",
            "first",
            "Remember it.",
        ]
        for identifier, expected in ((one, "first"), (two, "second")):
            saved = client.get(f"/api/runs/{identifier}").json()
            assert saved["run"]["model_config_snapshot"]["name"] == expected
            invocation = saved["model_invocations"][0]
            assert invocation["requested_model"] == expected
            assert invocation["actual_model"] == f"reported-lm_studio/{expected}"


def test_inference_capabilities_are_metadata_only_and_credential_safe(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "key": "original",
                        "format": "mlx",
                        "capabilities": {
                            "reasoning": {"allowed_options": ["off", "on"], "default": "on"}
                        },
                        "authorization": "never return",
                    }
                ]
            },
        )

    studio, _ = setup(monkeypatch, handler)
    with TestClient(studio.app) as client:
        result = client.post(
            "/api/agents/agent/inference-capabilities",
            json={"provider": "lmstudio", "name": "original"},
        )
        assert result.status_code == 200
        assert result.json()["thinking_modes"] == ["off", "on"]
        assert str(requests[0].url) == "http://localhost:1234/api/v1/models"
        assert requests[0].headers["authorization"] == "Bearer server-secret"
        assert "secret" not in result.text and "never return" not in result.text
        missing = client.post(
            "/api/agents/agent/inference-capabilities",
            json={"provider": "lmstudio", "name": "missing"},
        )
        assert missing.json()["source"] == "unavailable"


def test_registered_model_allowlist_is_optional_and_enforced(monkeypatch):
    from dataclasses import replace

    studio, _ = setup(
        monkeypatch,
        lambda _: httpx.Response(200, json={"data": [{"id": "original"}, {"id": "other"}]}),
    )
    studio.registry.agents["agent"] = replace(
        studio.registry.agents["agent"], allowed_models=(("lmstudio", "original"),)
    )
    with TestClient(studio.app) as client:
        assert client.get("/api/agents/agent").json()["allowed_models"] == [
            ["lmstudio", "original"]
        ]
        assert client.post("/api/agents/agent/models", json={"provider": "lmstudio"}).json()[
            "models"
        ] == ["original"]
        from tests.test_studio import ORIGIN

        with client.websocket_connect("/ws/chat", headers=ORIGIN) as ws:
            ws.send_json({"type": "start_conversation", "request_id": "start", "agent_id": "agent"})
            cid = ws.receive_json()["conversation_id"]
            ws.send_json(
                {
                    "type": "send_message",
                    "request_id": "send",
                    "conversation_id": cid,
                    "message": "hello",
                    "model": {"provider": "lmstudio", "name": "other"},
                }
            )
            assert ws.receive_json()["error"] == "model_not_allowed_for_agent"


def test_mlxserve_discovery_is_local_and_does_not_reuse_other_server_credentials(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [{"id": "org/model"}]})

    studio, _ = setup(monkeypatch, handler)
    with TestClient(studio.app) as client:
        result = client.post("/api/agents/agent/models", json={"provider": "mlxserve"})
        assert result.status_code == 200 and result.json()["models"] == ["org/model"]
    assert str(requests[0].url) == "http://127.0.0.1:11234/v1/models"
    assert "authorization" not in requests[0].headers

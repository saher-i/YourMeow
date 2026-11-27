"""Actual REST jobs, blind payloads, credential isolation and no graph/tool execution."""

import time
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("aiosqlite")
from fastapi.testclient import TestClient

from yourmeow import (
    AgentConfig,
    AgentResponse,
    MockBackend,
    ModelConfig,
    ToolCallRequest,
    ToolDefinition,
    YourMeow,
)
from yourmeow.sessions import SessionService
from yourmeow.sessions.sqlite import SQLiteRepository
from yourmeow.studio import Studio

MODEL = {
    "provider": "mock",
    "name": "first",
    "base_url": None,
    "temperature": None,
    "max_tokens": None,
}


def host(tmp_path, *, slow=False):
    executed = []
    requests = []

    def forbidden_tool(**kwargs):
        executed.append(kwargs)
        raise AssertionError("Executable tools must not run in Preference Lab")

    definition = ToolDefinition(
        name="calculate_savings",
        description="Calculate savings",
        input_schema={
            "type": "object",
            "properties": {"current_bill": {"type": "number"}, "target_bill": {"type": "number"}},
            "required": ["current_bill", "target_bill"],
        },
    )

    class NeverRuntime:
        async def run(self, **kwargs):
            raise AssertionError("Preference generation must not call a graph")

        def stream(self, **kwargs):
            raise AssertionError("Preference generation must not call a graph")

    class Agent(YourMeow):
        def get_tools(self):
            return [SimpleNamespace(definition=definition, function=forbidden_tool)]

    class Backend(MockBackend):
        async def run(self, **kwargs):
            requests.append(kwargs)
            if slow:
                import asyncio

                await asyncio.sleep(30)
            if kwargs["config"].model.name == "broken":
                raise ConnectionError("private provider details")
            if kwargs["config"].model.name == "secret":
                return AgentResponse(content="registered-key-value")
            if kwargs["config"].model.name == "first":
                return AgentResponse(
                    content="",
                    model="provider-private-model",
                    tool_calls=(
                        ToolCallRequest(
                            id="proposal",
                            name="calculate_savings",
                            arguments={"current_bill": 90, "target_bill": 0},
                        ),
                    ),
                )
            return AgentResponse(
                content="What monthly rate are you targeting?", model="another-private-model"
            )

    studio = Studio(sessions=SessionService(SQLiteRepository(tmp_path / "preferences.sqlite3")))
    studio.register_agent(
        agent_id="generic",
        model=ModelConfig(provider="mock", name="first", api_key="registered-key-value"),
        factory=lambda model: Agent(
            config=AgentConfig(name="Generic", model=model),
            backend=Backend(),
            runtime=NeverRuntime(),
            owns_backend=True,
        ),
    )
    return studio, executed, requests


def create(client, *, tools=True, synthetic=False, a="first", b="second"):
    dataset = client.post(
        "/api/preferences/datasets", json={"name": "Test preferences", "synthetic": synthetic}
    ).json()
    example_response = client.post(
        "/api/preferences/examples",
        json={
            "dataset_id": dataset["id"],
            "agent_id": "generic",
            "message": "My current bill is $90.",
            "include_tools": tools,
            "acknowledge_persistence": True,
        },
    )
    assert example_response.status_code == 201, example_response.text
    example = example_response.json()
    response = client.post(
        "/api/preferences/comparisons",
        json={
            "example_id": example["id"],
            "config_a": {**MODEL, "name": a},
            "config_b": {**MODEL, "name": b},
        },
    )
    assert response.status_code == 201, response.text
    return dataset, example, response.json()


def complete(client, identifier):
    for _ in range(500):
        response = client.get(f"/api/preferences/comparisons/{identifier}")
        assert response.status_code == 200, response.text
        data = response.json()
        if data["comparison"]["status"] not in ("pending", "generating"):
            return data
        time.sleep(0.005)
    raise AssertionError("Preference job did not terminate")


def test_api_blind_generation_tool_safety_human_labels_exports(tmp_path):
    studio, executed, requests = host(tmp_path)
    with TestClient(studio.app) as client:
        dataset, example, comparison = create(client)
        identifier = comparison["comparison"]["id"]
        assert (
            client.post(
                "/api/preferences/comparisons",
                json={
                    "example_id": example["id"],
                    "config_a": {**MODEL, "name": "   "},
                    "config_b": MODEL,
                },
            ).status_code
            == 422
        )
        assert all("provenance" not in c for c in comparison["candidates"])
        assert "candidate_ids" not in comparison["comparison"]
        assert (
            client.post(f"/api/preferences/comparisons/{identifier}/generate", json={}).status_code
            == 202
        )
        generated = complete(client, identifier)
        assert len(requests) == 2 and executed == []
        assert requests[0]["messages"] == requests[1]["messages"]
        assert requests[0]["tools"] == requests[1]["tools"]
        assert requests[0]["config"].model.api_key.get_secret_value() == "registered-key-value"
        assert all("model" not in c["response"] for c in generated["candidates"])
        assert "provider-private-model" not in str(generated)
        chosen = next(c["id"] for c in generated["candidates"] if c["response"]["content"])
        labelled = client.put(
            f"/api/preferences/comparisons/{identifier}/label",
            json={
                "outcome": "preferred",
                "chosen_candidate_id": chosen,
                "reason": "Asks for the missing rate",
                "tags": ["appropriate_clarification"],
            },
        )
        assert labelled.status_code == 200, labelled.text
        assert labelled.json()["label"]["label_source"] == "human"
        assert labelled.json()["label"]["chosen_candidate_id"] == chosen
        assert labelled.json()["candidates"][0]["provenance"]
        native = client.get(f"/api/preferences/datasets/{dataset['id']}/export").json()
        assert native["statistics"]["exported_strict_preferences"] == 1
        assert "target_bill" in native["jsonl"] and "registered-key-value" not in native["jsonl"]
        dpo = client.get(f"/api/preferences/datasets/{dataset['id']}/export?format=dpo").json()
        assert dpo["statistics"]["exclusion_reasons"] == {"tool_context_not_supported": 1}
        assert (
            client.put(
                f"/api/preferences/comparisons/{identifier}/label",
                json={"outcome": "tie", "expected_revision": 0},
            ).status_code
            == 409
        )
        assert (
            client.put(
                f"/api/preferences/comparisons/{identifier}/label",
                json={"outcome": "skip", "expected_revision": 1},
            ).json()["label"]["revision"]
            == 2
        )
        assert (
            client.get(f"/api/preferences/datasets/{dataset['id']}?labeling=skip").json()["counts"][
                "skip"
            ]
            == 1
        )
        assert (
            client.patch(
                f"/api/preferences/datasets/{dataset['id']}",
                json={"name": "Renamed", "description": "Reviewed"},
            ).json()["name"]
            == "Renamed"
        )
        assert client.delete(f"/api/preferences/datasets/{dataset['id']}").status_code == 204
        assert client.get("/api/preferences/datasets").json()["items"] == []


def test_requests_origins_cloud_confirmation_cancellation_and_redaction(tmp_path):
    studio, _, _ = host(tmp_path, slow=True)
    with TestClient(studio.app) as client:
        dataset, example, comparison = create(client)
        identifier = comparison["comparison"]["id"]
        assert (
            client.post(
                "/api/preferences/datasets",
                json={"name": "blocked"},
                headers={"origin": "https://evil.example"},
            ).status_code
            == 403
        )
        assert (
            client.put(
                f"/api/preferences/comparisons/{identifier}/label",
                json={"outcome": "skip"},
                headers={"origin": "https://evil.example"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/preferences/examples",
                json={"dataset_id": dataset["id"], "agent_id": "generic", "message": "no consent"},
            ).status_code
            == 422
        )
        assert (
            client.put(
                f"/api/preferences/comparisons/{identifier}/label",
                json={"outcome": "preferred", "chosen_candidate_id": "not-a-uuid"},
            ).status_code
            == 422
        )
        assert (
            client.post(f"/api/preferences/comparisons/{identifier}/generate", json={}).status_code
            == 202
        )
        assert (
            client.post(f"/api/preferences/comparisons/{identifier}/cancel").json()["comparison"][
                "status"
            ]
            == "cancelled"
        )
        cloud = client.post(
            "/api/preferences/comparisons",
            json={
                "example_id": example["id"],
                "config_a": {**MODEL, "provider": "openai"},
                "config_b": MODEL,
            },
        ).json()
        assert (
            client.post(
                f"/api/preferences/comparisons/{cloud['comparison']['id']}/generate", json={}
            ).status_code
            == 422
        )
        assert (
            client.put(
                f"/api/preferences/comparisons/{identifier}/label",
                json={"outcome": "skip", "label_source": "ai"},
            ).status_code
            == 422
        )
    studio, _, _ = host(tmp_path / "second")
    with TestClient(studio.app) as client:
        dataset, _, comparison = create(client, a="secret", b="second", tools=False)
        identifier = comparison["comparison"]["id"]
        client.post(f"/api/preferences/comparisons/{identifier}/generate", json={})
        generated = complete(client, identifier)
        assert "registered-key-value" not in str(generated)
        assert any(c["content_redacted"] for c in generated["candidates"])


def test_unconfigured_and_registered_context(tmp_path):
    with TestClient(Studio().app) as client:
        assert not client.get("/api/preferences/datasets").json()["available"]
        assert (
            client.post("/api/preferences/datasets", json={"name": "Unavailable"}).status_code
            == 409
        )
    studio, executed, _ = host(tmp_path)
    with TestClient(studio.app) as client:
        payload = client.get("/api/preferences/agents/generic/context").json()
        assert payload["tools"][0]["name"] == "calculate_savings" and executed == []
        assert client.get("/api/preferences/agents/missing/context").status_code == 404

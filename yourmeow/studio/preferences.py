"""Thin Preference Lab HTTP/job adapter. Generation never calls agent.run or a runtime."""

from contextlib import asynccontextmanager
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..core.agent import YourMeow
from ..core.config import ModelConfig
from ..core.models import Message, ToolDefinition
from ..preferences import MemoryPreferenceRepository, PreferenceService
from ..preferences.export import export_dataset
from ..preferences.generator import requires_remote_acknowledgement
from ..preferences.models import Outcome, QualityTag
from ..sessions import MemoryRepository, RecordingPolicy, SessionRepository
from ..sessions.export import all_records
from .protocol import PublicModel
from .registry import AgentRegistry


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class DatasetCreate(RequestModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    agent_filter: str | None = Field(default=None, max_length=100)
    synthetic: bool = False


class DatasetUpdate(RequestModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)


class ExampleCreate(RequestModel):
    dataset_id: UUID
    acknowledge_persistence: Literal[True]
    invocation_id: UUID | None = None
    agent_id: str | None = Field(default=None, max_length=100)
    message: str | None = Field(default=None, max_length=32000)
    history: tuple[Message, ...] = Field(default=(), max_length=1000)
    include_tools: bool = True

    @model_validator(mode="after")
    def input_source(self):
        if self.invocation_id:
            if self.message is not None or self.history or not self.include_tools:
                raise ValueError("Recorded invocation context must be used unchanged")
        elif not self.agent_id or not self.message or not self.message.strip():
            raise ValueError("Custom context requires a registered agent and nonempty message")
        return self


class ComparisonCreate(RequestModel):
    example_id: UUID
    config_a: PublicModel
    config_b: PublicModel
    original_a: bool = False

    @model_validator(mode="after")
    def valid_models(self):
        self.config_a.validated()
        self.config_b.validated()
        return self


class Generate(RequestModel):
    allow_cloud: bool = False


class Regenerate(RequestModel):
    candidate_id: UUID


class LabelRequest(RequestModel):
    outcome: Outcome
    chosen_candidate_id: UUID | None = None
    reason: str | None = Field(default=None, max_length=4000)
    tags: tuple[QualityTag, ...] = Field(default=(), max_length=11)
    expected_revision: int = Field(default=0, ge=0)
    label_source: Literal["human"] = "human"


def service_for(sources: SessionRepository | None) -> PreferenceService | None:
    if isinstance(sources, MemoryRepository):
        return PreferenceService(MemoryPreferenceRepository(sources), sources=sources)
    if sources is not None and type(sources).__module__ == "yourmeow.sessions.sqlite":
        from ..preferences.sqlite import SQLitePreferenceRepository

        return PreferenceService(SQLitePreferenceRepository(sources), sources=sources)
    return None


def routes(app: FastAPI, service: PreferenceService | None, registry: AgentRegistry) -> None:
    def configured() -> PreferenceService:
        if service is None:
            raise HTTPException(409, "Configure --session-db to enable Preference Lab storage")
        return service

    async def guard(operation):
        try:
            return await operation
        except ValidationError:
            raise HTTPException(422, "Invalid preference data or model configuration") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    def registered(agent_id: str):
        registration = registry.agents.get(agent_id)
        if registration is None:
            raise HTTPException(404, "This agent is not currently registered")
        return registration

    def resolve_model(agent_id: str, model: ModelConfig) -> ModelConfig:
        registration = registered(agent_id)
        if not registration.permits(model):
            raise ValueError("Model is not enabled for this registered agent")
        if (model.provider, model.base_url) == (
            registration.model.provider,
            registration.model.base_url,
        ):
            return model.model_copy(update={"api_key": registration.model.api_key or model.api_key})
        return model

    if service is not None and service.resolve_model is None:
        service.resolve_model = resolve_model

    @asynccontextmanager
    async def backend(agent_id: str, model: ModelConfig):
        registration = registered(agent_id)
        if not registration.permits(model):
            raise ValueError("Model is not enabled for this registered agent")
        # A secret is never transferred to a changed provider or endpoint.
        if (model.provider, model.base_url) == (
            registration.model.provider,
            registration.model.base_url,
        ):
            model = model.model_copy(update={"api_key": registration.model.api_key})
        agent = None
        try:
            agent = registration.factory(model)
            if not isinstance(agent, YourMeow):
                raise TypeError("Factory must return YourMeow")
            yield agent.backend  # Only this model boundary is invoked by CandidateGenerator.
        finally:
            if isinstance(agent, YourMeow):
                await agent.aclose()

    async def public_comparison(identifier: str) -> dict:
        active = configured()
        comparison = await active.required("preference_comparisons", identifier)
        labels = await active.repository.list("preference_labels", parent_id=identifier, limit=1)
        label = labels[0] if labels else None
        candidates = []
        for candidate_id in comparison.display_order:
            candidate = await active.required("preference_candidates", candidate_id)
            response = (
                candidate.response.model_dump(
                    mode="json", exclude={"model", "usage", "inference_metrics"}
                )
                if candidate.response
                else None
            )
            item = {
                "id": candidate.id,
                "status": candidate.status,
                "response": response,
                "error": candidate.error,
                "content_redacted": candidate.content_redacted,
            }
            if label:
                item["provenance"] = candidate.model_dump(mode="json")
            candidates.append(item)
        requires_cloud = False
        for candidate_key in comparison.candidate_ids:
            candidate = await active.required("preference_candidates", candidate_key)
            requires_cloud |= candidate.source == "generated" and requires_remote_acknowledgement(
                candidate.requested_model
            )
        return {
            "requires_cloud_acknowledgement": requires_cloud,
            "generation_error": active.generation_errors.get(identifier),
            "comparison": comparison.model_dump(mode="json", exclude={"candidate_ids"}),
            "candidates": candidates,
            "label": label,
            "provenance_locked": label is None,
            "example": await active.required("preference_examples", comparison.example_id),
        }

    @app.get("/api/preferences/datasets")
    async def datasets(limit: int = Query(50, ge=1, le=1000), offset: int = Query(0, ge=0)):
        if service is None:
            return {"available": False, "persistent": False, "items": []}
        rows = await service.repository.list("preference_datasets", limit=limit, offset=offset)
        return {
            "available": True,
            "persistent": service.repository.persistent,
            "items": [await service.summary(row.id) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    @app.post("/api/preferences/datasets", status_code=201)
    async def create_dataset(command: DatasetCreate):
        if command.agent_filter:
            registered(command.agent_filter)
        return await guard(configured().create_dataset(**command.model_dump()))

    @app.get("/api/preferences/datasets/{dataset_id}")
    async def dataset(
        dataset_id: UUID,
        limit: int = Query(50, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        labeling: Literal[
            "all", "labeled", "unlabeled", "preferred", "tie", "neither", "skip"
        ] = "all",
    ):
        active = configured()
        summary = await active.summary(str(dataset_id))
        from ..preferences.service import collect

        rows = await collect(active.repository, "preference_comparisons", str(dataset_id))
        comparisons = []
        for row in rows:
            labels = await active.repository.list("preference_labels", parent_id=row.id, limit=1)
            label = labels[0] if labels else None
            if labeling == "unlabeled" and label or labeling == "labeled" and not label:
                continue
            if labeling not in ("all", "labeled", "unlabeled") and (
                not label or label.outcome != labeling
            ):
                continue
            comparisons.append(
                {
                    "comparison": row.model_dump(
                        mode="json", exclude={"candidate_ids", "display_order"}
                    ),
                    "label": label,
                }
            )
        return {
            **summary,
            "comparisons": comparisons[offset : offset + limit],
            "total_filtered": len(comparisons),
        }

    @app.patch("/api/preferences/datasets/{dataset_id}")
    async def update_dataset(dataset_id: UUID, command: DatasetUpdate):
        return await guard(configured().update_dataset(str(dataset_id), **command.model_dump()))

    @app.delete("/api/preferences/datasets/{dataset_id}", status_code=204)
    async def delete_dataset(dataset_id: UUID):
        await configured().delete_dataset(str(dataset_id))
        return Response(status_code=204)

    @app.get("/api/preferences/agents/{agent_id}/context")
    async def agent_context(agent_id: str):
        registration = registered(agent_id)
        agent = None
        try:
            agent = registration.factory(registration.model.model_copy(deep=True))
            if not isinstance(agent, YourMeow):
                raise TypeError("Invalid factory")
            payload = {
                "system_prompt": agent.get_system_prompt(),
                "tools": [
                    (t if isinstance(t, ToolDefinition) else t.definition).model_dump(mode="json")
                    for t in agent.get_tools()
                ],
            }
            clean, changed = RecordingPolicy(
                mode="full",
                secrets=(registration.model.api_key,) if registration.model.api_key else (),
            ).clean(payload)
            return {**clean, "context_redacted": changed}

        except Exception:  # noqa: BLE001 - hide factory/provider initialization details
            raise HTTPException(
                422, "Could not initialize the registered agent; check backend dependencies"
            ) from None
        finally:
            if isinstance(agent, YourMeow):
                await agent.aclose()

    @app.get("/api/preferences/sources/{session_id}")
    async def sources(session_id: UUID):
        active = configured()
        if active.sources is None:
            raise HTTPException(409, "No recorded session repository configured")
        session = await active.sources.get("sessions", str(session_id))
        if session is None:
            raise HTTPException(404, "Unknown session")
        turns = []
        for turn in await all_records(active.sources, "turns", str(session_id)):
            invocations = []
            for invocation in await all_records(active.sources, "model_invocations", turn.run_id):
                try:
                    _, run, valid = await active.source(invocation.id)
                    item = {
                        "id": invocation.id,
                        "sequence": invocation.sequence,
                        "eligible": True,
                        "messages": valid.messages,
                        "tools": valid.tool_definitions,
                        "model": PublicModel.model_validate(
                            {
                                k: v
                                for k, v in run.model_config_snapshot.items()
                                if k in PublicModel.model_fields
                            }
                        ),
                    }
                except ValueError as exc:
                    item = {
                        "id": invocation.id,
                        "sequence": invocation.sequence,
                        "eligible": False,
                        "reason": str(exc),
                    }
                invocations.append(item)
            turns.append(
                {
                    "id": turn.id,
                    "sequence": turn.sequence,
                    "user_message": turn.user_message,
                    "run_id": turn.run_id,
                    "invocations": invocations,
                }
            )
        return {"session": session, "turns": turns}

    @app.post("/api/preferences/examples", status_code=201)
    async def create_example(command: ExampleCreate):
        active = configured()
        if command.invocation_id:
            return await guard(
                active.create_from_invocation(str(command.dataset_id), str(command.invocation_id))
            )
        registration = registered(command.agent_id)
        agent = None
        try:
            agent = registration.factory(registration.model.model_copy(deep=True))
            if not isinstance(agent, YourMeow):
                raise TypeError("Invalid factory")
            messages = (
                Message(role="system", content=agent.get_system_prompt()),
                *command.history,
                Message(role="user", content=command.message),
            )
            tools = (
                tuple(
                    t if isinstance(t, ToolDefinition) else t.definition for t in agent.get_tools()
                )
                if command.include_tools
                else ()
            )
            return await guard(
                active.create_custom(
                    str(command.dataset_id),
                    agent_id=command.agent_id,
                    agent_name=agent.config.name,
                    agent_version=agent.config.version,
                    messages=messages,
                    tools=tools,
                )
            )
        finally:
            if isinstance(agent, YourMeow):
                await agent.aclose()

    @app.get("/api/preferences/examples/{example_id}")
    async def example(example_id: UUID):
        return await configured().required("preference_examples", str(example_id))

    @app.post("/api/preferences/comparisons", status_code=201)
    async def create_comparison(command: ComparisonCreate):
        comparison = await guard(
            configured().create_comparison(
                str(command.example_id),
                command.config_a.validated(),
                command.config_b.validated(),
                original_a=command.original_a,
            )
        )
        return await public_comparison(comparison.id)

    @app.get("/api/preferences/comparisons/{comparison_id}")
    async def comparison(comparison_id: UUID):
        return await public_comparison(str(comparison_id))

    @app.post("/api/preferences/comparisons/{comparison_id}/generate", status_code=202)
    async def generate(comparison_id: UUID, command: Generate):
        active = configured()
        comparison = await active.required("preference_comparisons", str(comparison_id))
        example = await active.required("preference_examples", comparison.example_id)
        registered(example.agent_id)
        if comparison.status != "pending":
            raise HTTPException(
                409, "Create a comparison revision to regenerate historical candidates"
            )
        for identifier in comparison.candidate_ids:
            candidate = await active.required("preference_candidates", identifier)
            if (
                candidate.status == "pending"
                and requires_remote_acknowledgement(candidate.requested_model)
                and not command.allow_cloud
            ):
                raise HTTPException(
                    422, "Explicitly acknowledge non-local inference before generating candidates"
                )
        active.start_generation(str(comparison_id), backend, allow_remote=command.allow_cloud)
        return {"status": "accepted", "comparison_id": str(comparison_id)}

    @app.post("/api/preferences/comparisons/{comparison_id}/cancel")
    async def cancel(comparison_id: UUID):
        await configured().cancel(str(comparison_id))
        return await public_comparison(str(comparison_id))

    @app.post("/api/preferences/comparisons/{comparison_id}/regenerate", status_code=201)
    async def regenerate(comparison_id: UUID, command: Regenerate):
        revised = await guard(
            configured().regenerate(str(comparison_id), str(command.candidate_id))
        )
        return await public_comparison(revised.id)

    @app.delete("/api/preferences/comparisons/{comparison_id}", status_code=204)
    async def delete_comparison(comparison_id: UUID):
        await configured().delete_comparison(str(comparison_id))
        return Response(status_code=204)

    @app.put("/api/preferences/comparisons/{comparison_id}/label")
    async def label(comparison_id: UUID, command: LabelRequest):
        data = command.model_dump(exclude={"chosen_candidate_id"})
        data["chosen_candidate_id"] = (
            str(command.chosen_candidate_id) if command.chosen_candidate_id else None
        )
        await guard(configured().label(str(comparison_id), **data))
        return await public_comparison(str(comparison_id))

    @app.get("/api/preferences/datasets/{dataset_id}/export")
    async def export(
        dataset_id: UUID,
        format: Literal["native", "dpo"] = "native",
        download: bool = False,
        include_synthetic: bool = False,
    ):
        payload = await export_dataset(
            configured(), str(dataset_id), format=format, include_synthetic=include_synthetic
        )
        if not download:
            return payload
        import json

        return Response(
            payload["jsonl"],
            media_type="application/x-ndjson",
            headers={
                "Content-Disposition": f'attachment; filename="{dataset_id}-{format}.jsonl"',
                "X-Preference-Export-Statistics": json.dumps(
                    payload["statistics"], separators=(",", ":")
                ),
            },
        )

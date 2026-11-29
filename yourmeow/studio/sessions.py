"""Local session HTTP adapter; storage and recording live outside Studio."""

from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from ..sessions import RecordingPolicy, SessionBusy, SessionService, StorageError
from ..sessions.export import all_records, export_run, export_session, invocation_jsonl, json_export
from .registry import AgentRegistry


class CreateSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str = Field(min_length=1, max_length=100)
    recording_mode: Literal["metadata", "full"]
    title: str = Field(default="Untitled conversation", min_length=1, max_length=200)


class UpdateSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    archive: bool = False


def public_event(record) -> dict:
    payload = dict(record.payload)
    for key in (
        "model_input",
        "response_schema",
        "response",
        "tool_definitions",
        "request_provenance",
    ):
        payload.pop(key, None)
    return payload


def routes(app: FastAPI, service: SessionService, registry: AgentRegistry, origins) -> None:
    @app.exception_handler(StorageError)
    async def storage_error(request: Request, exc: StorageError):
        from fastapi.responses import JSONResponse

        return JSONResponse(
            {"detail": str(exc)}, status_code=409 if isinstance(exc, SessionBusy) else 400
        )

    @app.middleware("http")
    async def mutation_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if (
            request.method in ("POST", "PUT", "PATCH", "DELETE")
            and origin
            and origin not in origins()
        ):
            from fastapi.responses import JSONResponse

            return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
        return await call_next(request)

    def repository():
        if service.repository is None:
            raise HTTPException(
                409, "Persistent sessions are not configured; start with --session-db"
            )
        return service.repository

    async def session_exists(session_id: UUID):
        repo = repository()
        session = await repo.get("sessions", str(session_id))
        if session is None:
            raise HTTPException(404, "Unknown session")
        return session

    async def run_exists(run_id: UUID):
        record = await repository().get("runs", str(run_id))
        if record is None:
            raise HTTPException(404, "Unknown run")
        return record

    @app.get("/api/sessions")
    async def sessions(
        limit: int = Query(50, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        agent_id: str | None = None,
    ):
        repo = service.repository
        return {
            "persistent": bool(repo and repo.persistent),
            "items": await repo.list("sessions", agent_id=agent_id, limit=limit, offset=offset)
            if repo
            else [],
            "limit": limit,
            "offset": offset,
        }

    @app.post("/api/sessions", status_code=201)
    async def create(command: CreateSession):
        repository()
        registration = registry.agents.get(command.agent_id)
        if registration is None:
            raise HTTPException(404, "Unknown registered agent")
        handle = await service.create(
            command.agent_id,
            registration.name,
            policy=RecordingPolicy(mode=command.recording_mode),
            title=command.title,
        )
        return handle.session

    @app.get("/api/sessions/{session_id}")
    async def session(session_id: UUID):
        record = await session_exists(session_id)
        turns = await all_records(repository(), "turns", record.id)
        runs = []
        for turn in turns:
            run = await repository().get("runs", turn.run_id)
            events = await all_records(repository(), "runtime_events", run.id)
            runs.append({"run": run, "events": [public_event(e) for e in events], "turn": turn})
        extension = registry.agents.get(record.agent_id)
        interaction = (
            extension.interaction.view(record.metadata.get("interaction", {}))
            if extension and extension.interaction
            else None
        )
        return {
            "session": record,
            "runs": runs,
            "active": record.id in service.active,
            "interaction": interaction,
        }

    @app.patch("/api/sessions/{session_id}")
    async def update(session_id: UUID, command: UpdateSession):
        await session_exists(session_id)
        return await service.rename(str(session_id), command.title, archive=command.archive)

    @app.delete("/api/sessions/{session_id}", status_code=204)
    async def delete(session_id: UUID):
        await session_exists(session_id)
        if str(session_id) in service.active:
            raise SessionBusy("Cancel the active run before deleting")
        await repository().delete(str(session_id))
        return Response(status_code=204)

    @app.get("/api/sessions/{session_id}/turns")
    async def turns(
        session_id: UUID, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)
    ):
        await session_exists(session_id)
        return await repository().list(
            "turns", parent_id=str(session_id), limit=limit, offset=offset
        )

    @app.get("/api/runs/{run_id}")
    async def run(run_id: UUID):
        await run_exists(run_id)
        return await export_run(repository(), str(run_id))

    @app.get("/api/runs/{run_id}/events")
    async def events(
        run_id: UUID, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)
    ):
        await run_exists(run_id)
        return await repository().list(
            "runtime_events", parent_id=str(run_id), limit=limit, offset=offset
        )

    def download(data: dict, format: str, identifier: str):
        return Response(
            invocation_jsonl(data) if format == "jsonl" else json_export(data),
            media_type="application/x-ndjson" if format == "jsonl" else "application/json",
            headers={"Content-Disposition": f'attachment; filename="{identifier}.{format}"'},
        )

    @app.get("/api/sessions/{session_id}/export")
    async def session_export(session_id: UUID, format: Literal["json", "jsonl"] = "json"):
        await session_exists(session_id)
        return download(
            await export_session(repository(), str(session_id)), format, str(session_id)
        )

    @app.get("/api/runs/{run_id}/export")
    async def run_export(run_id: UUID, format: Literal["json", "jsonl"] = "json"):
        await run_exists(run_id)
        return download(await export_run(repository(), str(run_id)), format, str(run_id))

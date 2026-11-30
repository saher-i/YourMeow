"""Thin local WebSocket adapter. All execution stays in the registered agent runtime."""

import asyncio
import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, aclosing, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import UUID

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from ..core.agent import YourMeow
from ..core.config import ModelConfig
from ..planning import PlanningConfig
from ..preferences import PreferenceService
from ..runtime.models import RuntimeEvent
from ..sessions import RecordingPolicy, SessionHandle, SessionService, StorageError
from .interaction import StudioInteraction
from .models import routes as model_routes
from .preferences import routes as preference_routes
from .preferences import service_for
from .protocol import (
    LOCAL_PROVIDERS,
    Attach,
    Cancel,
    InteractionCommand,
    Send,
    ServerMessage,
    Start,
    client_command,
)
from .registry import AgentRegistration, AgentRegistry
from .sessions import routes


@dataclass
class Conversation:
    id: str
    agent_id: str
    handle: SessionHandle | None = None
    task: asyncio.Task | None = None
    run_id: str | None = None


class Studio:
    def __init__(
        self,
        *,
        frontend_dir: str | Path | None = None,
        sessions: SessionService | None = None,
        preferences: PreferenceService | None = None,
        resources: Callable[[], AbstractAsyncContextManager[None]] | None = None,
        allowed_origins: tuple[str, ...] = (
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ),
    ) -> None:
        self.registry = AgentRegistry()
        self.sessions = sessions or SessionService()
        self.preferences = preferences or service_for(self.sessions.repository)
        self.allowed_origins = allowed_origins
        self._connections: set[asyncio.Task] = set()
        self._tasks: set[asyncio.Task] = set()

        @asynccontextmanager
        async def lifespan(app: FastAPI):
            async with AsyncExitStack() as stack:
                if resources is not None:
                    await stack.enter_async_context(resources())
                await self.sessions.start()
                if self.preferences:
                    await self.preferences.start()
                try:
                    yield
                finally:
                    for task in [*self._tasks, *self._connections]:
                        task.cancel()
                    await asyncio.gather(*self._tasks, *self._connections, return_exceptions=True)
                    try:
                        if self.preferences:
                            await self.preferences.aclose()
                    finally:
                        await self.sessions.aclose()

        self.app = FastAPI(title="YourMeow Studio", lifespan=lifespan)
        self.app.add_middleware(
            TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
        )
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=list(allowed_origins),
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type"],
        )
        self.app.get("/api/health")(lambda: {"status": "ok", "service": "YourMeow Studio"})
        self.app.get("/api/agents")(lambda: [r.public() for r in self.registry.agents.values()])

        @self.app.get("/api/agents/{agent_id}")
        async def agent_info(agent_id: str) -> dict:
            registration = self.registry.agents.get(agent_id)
            if registration is None:
                raise HTTPException(404, "Unknown agent")
            return registration.public()

        routes(self.app, self.sessions, self.registry, lambda: self.allowed_origins)
        model_routes(self.app, self.registry)
        preference_routes(self.app, self.preferences, self.registry)
        self.app.websocket("/ws/chat")(self._socket)
        root = (
            Path(frontend_dir)
            if frontend_dir
            else Path(__file__).resolve().parents[2] / "apps/studio/dist"
        )
        if root.is_dir():
            self.app.mount("/assets", StaticFiles(directory=root / "assets"), name="assets")

            @self.app.get("/")
            async def index() -> FileResponse:
                return FileResponse(
                    root / "index.html",
                    headers={
                        "Content-Security-Policy": "default-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
                        "X-Content-Type-Options": "nosniff",
                        "Referrer-Policy": "no-referrer",
                    },
                )

        else:

            @self.app.get("/")
            async def missing_frontend() -> JSONResponse:
                return JSONResponse(
                    {
                        "error": "Frontend not built. Run npm ci && npm run build in apps/studio, then restart Studio."
                    },
                    status_code=503,
                )

    def register_agent(
        self,
        *,
        agent_id: str,
        factory: Callable[[ModelConfig], YourMeow],
        model: ModelConfig,
        name: str | None = None,
        description: str = "",
        examples: tuple[str, ...] = (),
        allowed_models: tuple[tuple[str, str], ...] | None = None,
        planning: PlanningConfig | None = None,
        planner_models: tuple[ModelConfig, ...] = (),
        router_models: tuple[ModelConfig, ...] = (),
        interaction: StudioInteraction | None = None,
    ) -> None:
        self.registry.register(
            AgentRegistration(
                agent_id,
                name or agent_id,
                factory,
                model,
                description,
                tuple(examples),
                allowed_models,
                planning,
                planner_models,
                router_models,
                interaction,
            )
        )

        if self.preferences is not None:
            self.preferences.protect_secret(model.api_key)
            if planning:
                self.preferences.protect_secret(planning.model.api_key)
                if planning.router:
                    self.preferences.protect_secret(planning.router.model.api_key)

    def run(self, *, port: int = 8000) -> None:
        import uvicorn

        self.allowed_origins = tuple(
            set(self.allowed_origins) | {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        )
        uvicorn.run(self.app, host="127.0.0.1", port=port, log_level="warning", ws_max_size=65536)

    async def _socket(self, websocket: WebSocket) -> None:
        if websocket.headers.get("origin") not in self.allowed_origins:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        connection_task = asyncio.current_task()
        self._connections.add(connection_task)
        conversations: dict[str, Conversation] = {}
        send_lock = asyncio.Lock()
        disconnected = False

        async def send(payload: dict) -> None:
            nonlocal disconnected
            if disconnected:
                return
            async with send_lock:
                try:
                    await websocket.send_json(
                        ServerMessage.model_validate(payload).model_dump(
                            mode="json", exclude_none=True
                        )
                    )
                except (WebSocketDisconnect, RuntimeError, OSError):
                    disconnected = True
                    raise asyncio.CancelledError() from None

        async def error(
            category: str, request_id: str | None = None, conversation_id: str | None = None
        ) -> None:
            await send(
                {
                    "type": "error",
                    "error": category,
                    "request_id": request_id,
                    "conversation_id": conversation_id,
                }
            )

        async def execute(conversation: Conversation, command: Send, model: ModelConfig) -> None:
            started = monotonic()
            agent = None
            run_id = None
            outcome = None
            execution = None
            cancelled = False

            def frame(kind: str, **data: Any) -> dict:
                return {
                    "type": kind,
                    "conversation_id": conversation.id,
                    "agent_id": conversation.agent_id,
                    "request_id": command.request_id,
                    "run_id": run_id,
                    "elapsed_seconds": monotonic() - started,
                    **data,
                }

            try:
                registration = self.registry.agents[conversation.agent_id]
                agent = registration.factory(model)
                if registration.interaction:
                    if conversation.handle.policy.mode == "full":
                        fresh = await self.sessions.attach(conversation.id)
                        conversation.handle = fresh
                    state = conversation.handle.session.metadata.get(
                        "interaction", registration.interaction.initialize(None, None)
                    )
                    if not registration.interaction.view(state).get("can_send", True):
                        raise ValueError("Interaction is not ready for messages")
                    registration.interaction.bind(agent, state)
                if not isinstance(agent, YourMeow) or agent.runtime is None:
                    raise ValueError("Studio agents must have a runtime")
                if registration.planning:
                    planning = (
                        command.planning.validated() if command.planning else registration.planning
                    )
                    original = registration.planning.model
                    planning = planning.model_copy(
                        update={
                            "model": planning.model.model_copy(
                                update={"request_timeout": original.request_timeout}
                            )
                        }
                    )
                    if (planning.model.provider, planning.model.base_url) == (
                        original.provider,
                        original.base_url,
                    ):
                        planning = planning.model_copy(
                            update={
                                "model": planning.model.model_copy(
                                    update={"api_key": original.api_key}
                                )
                            }
                        )
                    if planning.router and registration.planning.router:
                        original_router = registration.planning.router.model
                        routed = planning.router.model.model_copy(
                            update={"request_timeout": original_router.request_timeout}
                        )
                        if (routed.provider, routed.base_url) == (
                            original_router.provider,
                            original_router.base_url,
                        ):
                            routed = routed.model_copy(update={"api_key": original_router.api_key})
                        planning = planning.model_copy(
                            update={"router": planning.router.model_copy(update={"model": routed})}
                        )
                    agent.runtime = agent.runtime.with_planning(planning)
                execution = self.sessions.execution(conversation.handle, agent, command.message)
                async with aclosing(execution.stream()) as events:
                    async for event in events:
                        if not isinstance(event, RuntimeEvent):
                            raise TypeError("Studio requires runtime events")
                        run_id = event.run_id
                        conversation.run_id = run_id
                        payload = event.model_dump(
                            mode="json",
                            exclude={
                                "result",
                                "model_input",
                                "response_schema",
                                "tool_definitions",
                                "response",
                                "request_provenance",
                                "model_config_snapshot",
                            },
                        )
                        if payload.get("planning"):
                            payload["planning"].pop("output_text", None)
                            if payload["planning"].get("router"):
                                payload["planning"]["router"].pop("output_text", None)
                                payload["planning"]["router"].pop("input_text", None)
                            if conversation.handle.policy.mode == "metadata":
                                payload["planning"]["decision"] = None
                            secrets = tuple(
                                s
                                for s in (
                                    *conversation.handle.policy.secrets,
                                    registration.planning.model.api_key
                                    if registration.planning
                                    else None,
                                    registration.planning.router.model.api_key
                                    if registration.planning and registration.planning.router
                                    else None,
                                    agent.config.model.api_key,
                                )
                                if s is not None
                            )
                            policy = conversation.handle.policy.model_copy(
                                update={"secrets": secrets}
                            )
                            payload["planning"], _ = policy.clean(payload["planning"])
                        # Complete validated calls are emitted separately. Never publish raw fragments
                        # or full graph history to the browser.
                        if event.model_event and event.model_event.type == "tool_call_delta":
                            continue
                        if event.result is not None:
                            payload["result"] = {
                                "status": event.result.status,
                                "response": event.result.response.model_dump(mode="json")
                                if event.result.status == "completed" and event.result.response
                                else None,
                                "error": event.result.error,
                            }
                        outgoing = frame("runtime_event", event=payload)
                        if event.type in ("run_completed", "run_failed"):
                            outcome = outgoing
                        else:
                            await send(outgoing)
                if outcome is None:
                    raise ValueError("Runtime ended without a terminal event")
            except asyncio.CancelledError:
                cancelled = True
                outcome = frame("run_cancelled")

            except Exception:  # noqa: BLE001 - sanitize factory/provider errors
                outcome = frame("run_failed", error="execution_failed")

            finally:
                try:
                    if isinstance(agent, YourMeow):
                        await agent.aclose()
                except Exception:  # noqa: BLE001 - sanitize cleanup failures too
                    if not cancelled:
                        outcome = frame("run_failed", error="cleanup_failed")

                if conversation.task is asyncio.current_task():
                    conversation.task = None
                    conversation.run_id = None
            # Publish the terminal frame only once cleanup/history are ready for a new turn.
            if outcome is not None:
                registration = self.registry.agents[conversation.agent_id]
                if registration.interaction:
                    application = agent.get_session_state() if isinstance(agent, YourMeow) else None
                    state = application or conversation.handle.session.metadata.get(
                        "interaction", {}
                    )
                    outcome["interaction"], _ = conversation.handle.policy.clean(
                        registration.interaction.view(state)
                    )
                outcome["elapsed_seconds"] = monotonic() - started
                if execution is not None:
                    outcome["recording_status"] = execution.recording_status
                    outcome["warning"] = execution.warning
                await send(outcome)
            if cancelled:
                raise asyncio.CancelledError()

        try:
            while True:
                try:
                    packet = await websocket.receive()
                    if packet["type"] == "websocket.disconnect":
                        raise WebSocketDisconnect()
                    raw = packet.get("text")
                    if not isinstance(raw, str):
                        await error("invalid_message")
                        continue
                    if len(raw) > 65536:
                        await error("message_too_large")
                        continue
                    command = client_command.validate_json(raw)
                except ValidationError:
                    try:
                        invalid = json.loads(raw)
                    except ValueError:
                        invalid = {}
                    request_id = invalid.get("request_id") if isinstance(invalid, dict) else None
                    conversation_id = (
                        invalid.get("conversation_id") if isinstance(invalid, dict) else None
                    )
                    await error(
                        "invalid_message",
                        request_id
                        if isinstance(request_id, str) and len(request_id) <= 100
                        else None,
                        conversation_id
                        if isinstance(conversation_id, str) and len(conversation_id) <= 100
                        else None,
                    )
                    continue
                if isinstance(command, (Start, Attach)):
                    try:
                        if isinstance(command, Start):
                            registration = self.registry.agents.get(command.agent_id)
                            if registration is None:
                                await error("unknown_agent", command.request_id)
                                continue
                            if len(conversations) >= 50:
                                await error("conversation_limit", command.request_id)
                                continue
                            state = None
                            if registration.interaction:
                                if command.mode and command.mode not in {
                                    item["id"] for item in registration.interaction.modes()
                                }:
                                    raise ValueError("Unknown interaction mode")
                                state = registration.interaction.initialize(
                                    command.mode, command.setup
                                )
                            elif command.mode or command.setup:
                                raise ValueError("Agent has no registered interaction modes")
                            handle = await self.sessions.create(
                                command.agent_id,
                                registration.name,
                                policy=RecordingPolicy(mode=command.recording_mode),
                            )
                            if state is not None:
                                await self.sessions.update_metadata(
                                    handle,
                                    lambda metadata, state=state: {
                                        **metadata,
                                        "interaction": state,
                                    },
                                )
                        else:
                            UUID(command.conversation_id)
                            handle = await self.sessions.attach(command.conversation_id)
                            if handle.session.agent_id not in self.registry.agents:
                                raise StorageError("Unknown registered agent")
                        conversation = conversations.get(handle.session.id)
                        if conversation is None:
                            conversation = Conversation(
                                handle.session.id, handle.session.agent_id, handle
                            )
                            conversations[conversation.id] = conversation
                        await send(
                            {
                                "type": "conversation_created",
                                "conversation_id": conversation.id,
                                "agent_id": conversation.agent_id,
                                "request_id": command.request_id,
                                "recording_mode": handle.session.recording_mode,
                                "interaction": self.registry.agents[
                                    conversation.agent_id
                                ].interaction.view(handle.session.metadata.get("interaction", {}))
                                if self.registry.agents[conversation.agent_id].interaction
                                else None,
                            }
                        )
                    except (StorageError, ValueError):
                        await error("session_unavailable", command.request_id)
                else:
                    conversation = conversations.get(command.conversation_id)
                    if conversation is None:
                        await error("unknown_conversation", command.request_id)
                        continue
                    if isinstance(command, InteractionCommand):
                        extension = self.registry.agents[conversation.agent_id].interaction
                        try:
                            if extension is None:
                                raise ValueError("No interaction registered")
                            if conversation.task and not conversation.task.done():
                                raise StorageError("Stop the current run before using controls")
                            await self.sessions.update_metadata(
                                conversation.handle,
                                lambda metadata, extension=extension, command=command: {
                                    **metadata,
                                    "interaction": extension.apply(
                                        metadata.get("interaction", {}),
                                        command.action,
                                        command.payload,
                                    ),
                                },
                            )
                            view, _ = conversation.handle.policy.clean(
                                extension.view(conversation.handle.session.metadata["interaction"])
                            )
                            await send(
                                {
                                    "type": "interaction_state",
                                    "conversation_id": conversation.id,
                                    "request_id": command.request_id,
                                    "interaction": view,
                                }
                            )
                        except (ValueError, StorageError):
                            await error(
                                "invalid_interaction_action", command.request_id, conversation.id
                            )
                    elif isinstance(command, Cancel):
                        if (
                            conversation.task
                            and not conversation.task.done()
                            and conversation.run_id == command.run_id
                        ):
                            conversation.task.cancel()
                            await asyncio.gather(conversation.task, return_exceptions=True)
                        else:
                            await error("stale_run", command.request_id, conversation.id)
                    elif isinstance(command, Send):
                        if not command.message.strip():
                            await error("empty_message", command.request_id, conversation.id)
                            continue
                        if conversation.task and not conversation.task.done():
                            await error("run_active", command.request_id, conversation.id)
                            continue
                        registration = self.registry.agents[conversation.agent_id]
                        try:
                            model = (
                                command.model.validated()
                                if command.model
                                else registration.model.model_copy(deep=True)
                            )
                            model = model.model_copy(
                                update={"request_timeout": registration.model.request_timeout}
                            )
                            if not registration.permits(model):
                                await error(
                                    "model_not_allowed_for_agent",
                                    command.request_id,
                                    conversation.id,
                                )
                                continue
                            if command.planning and registration.planning is None:
                                await error(
                                    "planning_not_configured", command.request_id, conversation.id
                                )
                                continue
                            planning = (
                                command.planning.validated()
                                if command.planning
                                else registration.planning
                            )
                            if (
                                model.provider not in LOCAL_PROVIDERS
                                or (
                                    planning
                                    and planning.reasoning_mode == "adaptive"
                                    and planning.router
                                    and planning.router.enabled
                                    and planning.router.model.provider not in LOCAL_PROVIDERS
                                )
                                or (
                                    planning
                                    and planning.enabled
                                    and planning.model.provider not in LOCAL_PROVIDERS
                                )
                            ) and not command.allow_cloud:
                                await error(
                                    "cloud_confirmation_required",
                                    command.request_id,
                                    conversation.id,
                                )
                                continue
                            # Never forward a registered secret to a changed endpoint/provider.
                            if (model.provider, model.base_url) == (
                                registration.model.provider,
                                registration.model.base_url,
                            ):
                                model = model.model_copy(
                                    update={"api_key": registration.model.api_key}
                                )
                        except ValidationError:
                            await error("invalid_model_config", command.request_id, conversation.id)
                            continue
                        conversation.task = asyncio.create_task(
                            execute(conversation, command, model)
                        )
                        self._tasks.add(conversation.task)
                        conversation.task.add_done_callback(self._tasks.discard)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            disconnected = True
            tasks = [c.task for c in conversations.values() if c.task and not c.task.done()]
            for task in tasks:
                task.cancel()
            await asyncio.shield(asyncio.gather(*tasks, return_exceptions=True))
            conversations.clear()
            self._connections.discard(connection_task)

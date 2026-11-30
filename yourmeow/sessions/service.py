"""Agent-agnostic session lifecycle shared by Studio, CLI and future consumers."""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import timedelta

from pydantic import SecretStr

from ..core.agent import YourMeow
from ..core.models import Message
from ..runtime.models import ExecutionContext, RunResult, RuntimeEvent
from .models import Run, Session, Task, Turn, identifier, now
from .policy import RecordingPolicy, fingerprint
from .recorder import SessionRecorder
from .repository import SessionBusy, SessionRepository, StorageError


@dataclass
class SessionHandle:
    session: Session
    history: list[Message] = field(default_factory=list)
    readonly: bool = False
    policy: RecordingPolicy = field(default_factory=RecordingPolicy)


class SessionService:
    def __init__(
        self,
        repository: SessionRepository | None = None,
        *,
        deletion_hooks: Sequence[Callable[[str], Awaitable[None]]] = (),
    ) -> None:
        self.deletion_hooks = tuple(deletion_hooks)
        self.repository = repository
        self.active: set[str] = set()
        self.started = False
        self._start_lock = asyncio.Lock()

    async def start(self) -> None:
        async with self._start_lock:
            if self.started:
                return
            if self.repository:
                await self.repository.open()
                try:
                    await self.repository.acquire_writer()
                    await self.repository.recover()
                except BaseException:
                    await self.repository.aclose()
                    raise
            self.started = True

    async def aclose(self) -> None:
        if self.active:
            raise SessionBusy("Cancel active executions before closing session service")
        if self.repository:
            await self.repository.aclose()
        self.started = False

    async def create(
        self,
        agent_id: str,
        agent_name: str,
        *,
        policy: RecordingPolicy | None = None,
        title: str = "Untitled conversation",
    ) -> SessionHandle:
        await self.start()
        policy = policy or RecordingPolicy()
        policy.clean({})  # Validate patterns before any run.
        session = Session(
            agent_id=agent_id,
            agent_name=agent_name,
            title=title,
            recording_mode=policy.mode,
            policy=policy.model_dump(mode="json"),
            restorable=policy.mode == "full",
        )
        if policy.mode != "off":
            if self.repository is None:
                raise StorageError("Configure a session repository before enabling recording")
            data, changed = policy.clean(session.model_dump(mode="json"))
            session = Session.model_validate(data)
            session.content_redacted = changed
            session.restorable &= not changed
            await self.repository.save(session)
        return SessionHandle(session=session, policy=policy)

    async def attach(self, session_id: str) -> SessionHandle:
        await self.start()
        session = await self.repository.get("sessions", session_id) if self.repository else None
        if not isinstance(session, Session):
            raise StorageError("Unknown recorded session")
        return SessionHandle(
            session=session,
            history=await self.repository.history(session_id) if session.restorable else [],
            readonly=not session.restorable or session.status == "archived",
            policy=RecordingPolicy.model_validate(session.policy),
        )

    async def update_metadata(self, handle: SessionHandle, transform) -> None:
        """Serialize local consumer controls against runs; persist content only in full mode."""
        sid = handle.session.id
        if sid in self.active:
            raise SessionBusy("A run or control update is active")
        if handle.readonly:
            raise StorageError("This session is read-only")
        self.active.add(sid)
        try:
            if handle.policy.mode != "off" and self.repository:
                current = await self.repository.get("sessions", sid)
                if current is None or current.status == "archived":
                    raise StorageError("Session is unavailable")
                if current.restorable:
                    handle.session = current
            metadata = transform(dict(handle.session.metadata))
            handle.session.metadata = metadata
            handle.session.updated_at = now()
            if handle.policy.mode != "off" and self.repository:
                saved = handle.session.model_copy(deep=True)
                if handle.policy.mode != "full":
                    saved.metadata = (
                        {
                            "interaction": {
                                "mode": metadata["interaction"].get("mode"),
                                "content_retained": False,
                            }
                        }
                        if "interaction" in metadata
                        else {}
                    )
                data, changed = handle.policy.clean(saved.model_dump(mode="json"))
                saved = Session.model_validate(data)
                if changed:
                    saved.content_redacted = True
                    saved.restorable = False
                await self.repository.save(saved)
        finally:
            self.active.discard(sid)

    async def rename(
        self, session_id: str, title: str | None = None, *, archive: bool = False
    ) -> Session:
        handle = await self.attach(session_id)
        if session_id in self.active:
            raise SessionBusy("Session has an active run")
        if title is not None:
            clean, changed = handle.policy.clean(title)
            handle.session.title = clean
            if changed:
                handle.session.content_redacted = True
        if archive:
            handle.session.status = "archived"
        handle.session.updated_at = now()
        await self.repository.save(handle.session)
        return handle.session

    async def create_task(
        self, session_id: str, *, objective: str, constraints: dict | None = None
    ) -> Task:
        handle = await self.attach(session_id)
        task = Task(
            session_id=session_id,
            objective=objective if handle.policy.mode == "full" else None,
            constraints=constraints if handle.policy.mode == "full" else None,
        )
        data, _ = handle.policy.clean(task.model_dump(mode="json"))
        task = Task.model_validate(data)
        await self.repository.save(task)
        return task

    async def delete(self, session_id: str) -> None:
        """Remove consumer-derived data before deleting the authoritative source.

        Failure aborts deletion so callers can retry cleanup; no raw content is
        handed to hooks. All application deletion paths use this boundary.
        """
        if session_id in self.active:
            raise SessionBusy("Cancel the active run before deleting")
        for hook in self.deletion_hooks:
            await hook(session_id)
        if self.repository:
            await self.repository.delete(session_id)

    async def cleanup(self, *, retention_days: int) -> int:
        if retention_days < 1:
            raise ValueError("Retention must be at least one day")
        if self.repository is None:
            return 0
        cutoff, removed, offset = now() - timedelta(days=retention_days), 0, 0
        sessions = []
        while batch := await self.repository.list("sessions", limit=1000, offset=offset):
            sessions.extend(batch)
            offset += len(batch)
        for session in sessions:
            if session.updated_at < cutoff and session.id not in self.active:
                await self.delete(session.id)
                removed += 1
        return removed

    def execution(
        self, handle: SessionHandle, agent: YourMeow, message: str, *, task_id: str | None = None
    ) -> "RecordedExecution":
        return RecordedExecution(self, handle, agent, message, task_id)


class RecordedExecution:
    """One-shot execution. Inspect warning/recording_status separately from the agent result."""

    def __init__(
        self,
        service: SessionService,
        handle: SessionHandle,
        agent: YourMeow,
        message: str,
        task_id: str | None,
    ) -> None:
        self.service, self.handle, self.agent, self.message, self.task_id = (
            service,
            handle,
            agent,
            message,
            task_id,
        )
        self.recorder: SessionRecorder | None = None
        self.used = False
        self.result: RunResult | None = None

    @property
    def warning(self) -> str | None:
        return self.recorder.warning if self.recorder else None

    @property
    def recording_status(self) -> str:
        return self.recorder.run.recording_status if self.recorder else "off"

    async def _prepare(self) -> ExecutionContext | None:
        if self.used:
            raise ValueError("Execution is one-shot")
        self.used = True
        if self.handle.readonly:
            raise StorageError(
                "This session lacks complete retained context; start a new conversation"
            )
        if self.agent.runtime is None:
            raise ValueError("Session execution requires an agent runtime")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("message must be a nonempty string")
        await self.service.start()
        session = self.handle.session
        if session.id in self.service.active:
            raise SessionBusy("A run is already active for this session")
        self.service.active.add(session.id)
        try:
            if session.recording_mode == "off":
                return None
            current = await self.service.repository.get("sessions", session.id)
            if current is None:
                raise StorageError("Recorded session was deleted")
            if current.status == "archived":
                raise StorageError("Archived sessions are read-only")
            live_metadata = self.handle.session.metadata
            self.handle.session = session = current
            if session.recording_mode != "full":
                session.metadata = live_metadata
            if session.restorable:
                self.handle.history = await self.service.repository.history(session.id)
            if "interaction" in session.metadata:
                self.agent.set_session_state(session.metadata["interaction"])
            # Preserve independent per-agent credentials; never persist secret values or hashes.
            secrets = list(self.handle.policy.secrets)
            secrets.extend(
                SecretStr(value)
                for name, value in os.environ.items()
                if value and name.endswith(("_API_KEY", "_API_TOKEN"))
            )
            if self.agent.config.model.api_key:
                secrets.append(SecretStr(self.agent.config.model.api_key.get_secret_value()))
            planning = getattr(self.agent.runtime, "planning", None)
            if planning and planning.model.api_key:
                secrets.append(planning.model.api_key)
            if planning and planning.router and planning.router.model.api_key:
                secrets.append(planning.router.model.api_key)
            policy = self.handle.policy.model_copy(update={"secrets": tuple(secrets)})
            run_id, turn_id = identifier(), identifier()
            config, _ = policy.clean(self.agent.config.model.model_dump(mode="json"))
            prompt, _ = policy.clean(self.agent.get_system_prompt())
            from ..core.models import ToolDefinition

            schemas = [
                (t if isinstance(t, ToolDefinition) else t.definition).model_dump(mode="json")
                for t in self.agent.get_tools()
            ]
            schemas, _ = policy.clean(schemas)
            run = Run(
                id=run_id,
                session_id=session.id,
                turn_id=turn_id,
                agent_id=session.agent_id,
                agent_version=self.agent.config.version,
                model_config_snapshot=config,
                runtime_config=getattr(self.agent.runtime, "config", None).model_dump(mode="json")
                if getattr(self.agent.runtime, "config", None) is not None
                else {},
                prompt_fingerprint=fingerprint(prompt),
                tool_fingerprints={t["name"]: fingerprint(t) for t in schemas},
            )
            user, changed = policy.clean(self.message)
            if changed:
                session.content_redacted = True
                session.restorable = False
            turn = Turn(
                id=turn_id,
                session_id=session.id,
                task_id=self.task_id,
                run_id=run_id,
                sequence=1,
                user_message=user if policy.mode == "full" else None,
            )
            recorded_session = (
                session
                if policy.mode == "full"
                else session.model_copy(
                    update={
                        "metadata": {
                            "interaction": {
                                "mode": session.metadata["interaction"].get("mode"),
                                "content_retained": False,
                            }
                        }
                        if "interaction" in session.metadata
                        else {}
                    }
                )
            )
            await self.service.repository.begin(recorded_session, turn, run)
            self.recorder = SessionRecorder(
                self.service.repository, recorded_session, turn, run, policy
            )
            return ExecutionContext(run_id, self.recorder)
        except BaseException:
            self.service.active.discard(session.id)
            raise

    async def _finalize(
        self, status: str, result: RunResult | None = None, error: str | None = None
    ) -> None:
        try:
            history = None
            if result and status == "completed":
                history = list(result.messages)
                # Remove only the framework's injected prompt, retaining custom graph context.
                prompt = self.agent.get_system_prompt()
                for i, m in enumerate(history):
                    if m.role == "system" and m.content == prompt:
                        history.pop(i)
                        break
                self.handle.history = history
            application = self.agent.get_session_state()
            if application is not None:
                self.handle.session.metadata["interaction"] = application
                if self.recorder and self.handle.policy.mode == "full":
                    clean, changed = self.recorder.policy.clean(application)
                    self.recorder.session.metadata["interaction"] = clean
                    if changed:
                        self.recorder.session.content_redacted = True
                        self.recorder.session.restorable = False
            if self.recorder:
                await self.recorder.finish(status, result, error=error, history=history)
        finally:
            self.service.active.discard(self.handle.session.id)

    async def _finish(
        self, status: str, result: RunResult | None = None, error: str | None = None
    ) -> None:
        # Await finalization even if cancellation arrives during a database transaction.
        task = asyncio.create_task(self._finalize(status, result, error))
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            await task
            raise

    async def run(self) -> RunResult:
        context = await self._prepare()
        try:
            result = await self.agent.run(
                self.message, history=self.handle.history, context=context
            )
            self.result = result
            await self._finish(result.status, result)
            return result
        except asyncio.CancelledError:
            await asyncio.shield(self._finish("cancelled", error="execution_cancelled"))
            raise
        except Exception:
            await self._finish("failed", error="execution_failed")
            raise

    async def stream(self) -> AsyncIterator[RuntimeEvent]:
        context = await self._prepare()
        terminal = None
        final_event = None
        try:
            async with aclosing(
                self.agent.stream(self.message, history=self.handle.history, context=context)
            ) as events:
                async for event in events:
                    if event.type == "final_response":
                        final_event = event
                    elif event.type in ("run_completed", "run_failed"):
                        terminal = event
                        self.result = event.result
                    else:
                        yield event
            if terminal is None or terminal.result is None:
                raise ValueError("Runtime ended without a terminal result")
            await self._finish(terminal.result.status, terminal.result)
            if final_event is not None:
                yield final_event
            yield terminal
        except (asyncio.CancelledError, GeneratorExit):
            if not self.recorder or not self.recorder.finished:
                await asyncio.shield(self._finish("cancelled", error="execution_cancelled"))
            raise
        except Exception:
            await self._finish("failed", error="execution_failed")
            raise

"""Ordered, awaited recording with explicit execution/recording outcome separation."""

import asyncio
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from ..core.models import Message, TokenUsage
from ..runtime.models import RunResult, RuntimeEvent
from .models import ModelInvocation, RecordedEvent, Run, Session, ToolExecution, Turn, now
from .policy import RecordingPolicy, fingerprint
from .repository import SessionRepository, StorageError


def correlated(*parts: object) -> str:
    return str(uuid5(NAMESPACE_URL, ":".join(map(str, parts))))


class SessionRecorder:
    """No queue: storage backpressure preserves order. Initialization failures stop execution;
    later failures are observable and do not discard an otherwise successful agent result.
    """

    def __init__(
        self,
        repository: SessionRepository,
        session: Session,
        turn: Turn,
        run: Run,
        policy: RecordingPolicy,
    ) -> None:
        self.repository, self.session, self.turn, self.run = repository, session, turn, run
        self.policy = policy
        self.seen: set[str] = set()
        self.sequence = 0
        self.invocations: dict[int, ModelInvocation] = {}
        self.tools: dict[tuple[int, str], ToolExecution] = {}
        self.started = monotonic()
        self.failed = False
        self.finished = False
        self.warning: str | None = None
        self.lock = asyncio.Lock()

    def sanitized(self, record):
        data, changed = self.policy.clean(record.model_dump(mode="json"))
        if changed:
            self.session.content_redacted = True
            self.session.restorable = False
        return type(record).model_validate(data)

    async def __call__(self, event: RuntimeEvent) -> None:
        async with self.lock:
            if event.event_id in self.seen or self.finished:
                return
            self.seen.add(event.event_id)
            self.sequence += 1
            self.run.model_calls = max(self.run.model_calls, event.model_calls)
            self.run.tool_calls = max(self.run.tool_calls, event.tool_calls)
            full = self.policy.mode == "full"
            records = []
            if event.planning:
                planning = event.planning.model_dump(mode="json")
                if not full:
                    planning.pop("decision", None)
                    planning.pop("output_text", None)
                    if planning.get("router"):
                        planning["router"].pop("output_text", None)
                        planning["router"].pop("input_text", None)
                self.run.planning = planning
            if event.model_config_snapshot:
                self.run.model_config_snapshot = event.model_config_snapshot
            invocation = self.invocations.get(event.model_calls)
            if event.type == "model_started":
                invocation = ModelInvocation(
                    id=correlated(self.run.id, "model", event.model_calls),
                    run_id=self.run.id,
                    sequence=event.model_calls,
                    provider=self.run.model_config_snapshot["provider"],
                    requested_model=self.run.model_config_snapshot["name"],
                    started_at=event.timestamp,
                    messages=event.model_input if full else None,
                    response_schema=event.response_schema if full else None,
                    tool_definitions=event.tool_definitions if full else None,
                    request_provenance=event.request_provenance,
                )
                prompts, _ = self.policy.clean(
                    [
                        m.model_dump(mode="json")
                        for m in (event.model_input or ())
                        if m.role in ("system", "developer")
                    ]
                )
                definitions, _ = self.policy.clean(
                    [t.model_dump(mode="json") for t in (event.tool_definitions or ())]
                )
                invocation.prompt_fingerprint = fingerprint(prompts)
                invocation.tool_fingerprints = {t["name"]: fingerprint(t) for t in definitions}
                self.invocations[event.model_calls] = invocation
                records.append(invocation)
            if event.type in ("model_completed", "model_failed") and invocation:
                invocation.status = (
                    "failed"
                    if event.error or (event.response and event.response.completion_issue)
                    else "completed"
                )
                invocation.error = event.error or (
                    event.response.completion_issue if event.response else None
                )
                invocation.finished_at = event.timestamp
                invocation.duration_seconds = event.duration_seconds
                invocation.time_to_first_token_seconds = event.time_to_first_token_seconds
                invocation.usage = event.usage
                invocation.inference_metrics = event.inference_metrics
                invocation.actual_model = event.response.model if event.response else None
                invocation.finish_reason = event.response.finish_reason if event.response else None
                invocation.response = event.response if full else None
                records.append(invocation)
            tool = self.tools.get((event.model_calls, event.tool_call_id))
            if event.type == "tool_requested" and invocation:
                tool = ToolExecution(
                    id=correlated(invocation.id, "tool", event.tool_call_id),
                    run_id=self.run.id,
                    invocation_id=invocation.id,
                    tool_call_id=event.tool_call_id,
                    tool_name=event.tool_name,
                    arguments=event.tool_call.arguments if full and event.tool_call else None,
                    started_at=event.timestamp,
                )
                self.tools[(event.model_calls, event.tool_call_id)] = tool
                records.append(tool)
            if event.type in ("tool_completed", "tool_failed") and tool:
                tool.status = "completed" if event.type == "tool_completed" else "failed"
                tool.result = event.tool_result if full else None
                tool.duration_seconds = event.duration_seconds
                tool.finished_at = event.timestamp
                tool.error = event.error
                records.append(tool)
            payload = event.model_dump(
                mode="json",
                exclude={
                    "result",
                    "model_input",
                    "response_schema",
                    "tool_definitions",
                    "response",
                    "request_provenance",
                },
            )
            if event.result:
                payload["result"] = {
                    "status": event.result.status,
                    "error": event.result.error,
                    "response": event.result.response.model_dump(mode="json")
                    if full and event.result.status == "completed" and event.result.response
                    else None,
                }
            if not full:
                payload = {
                    key: payload[key]
                    for key in (
                        "type",
                        "run_id",
                        "agent",
                        "node",
                        "model_calls",
                        "tool_calls",
                        "duration_seconds",
                        "usage",
                        "inference_metrics",
                        "cache",
                        "error",
                        "tool_call_id",
                        "tool_name",
                    )
                    if key in payload
                }
                # No streamed text or tool content survives metadata mode.
            recorded = RecordedEvent(
                id=event.event_id,
                run_id=self.run.id,
                sequence=self.sequence,
                type=event.type,
                timestamp=event.timestamp,
                node=event.node,
                invocation_id=invocation.id if invocation else None,
                tool_execution_id=tool.id if tool else None,
                payload=payload,
            )
            if not self.failed:
                try:
                    clean = [self.sanitized(r) for r in (*records, recorded, self.run)]
                    await self.repository.save(*clean, self.session)
                except asyncio.CancelledError:
                    self.failed = True
                    self.warning = "recording_interrupted"
                    raise
                except (StorageError, ValueError, TypeError):
                    self.failed = True
                    self.warning = "recording_write_failed"

    async def finish(
        self,
        status: str,
        result: RunResult | None = None,
        *,
        error: str | None = None,
        history: list[Message] | None = None,
    ) -> None:
        async with self.lock:
            if self.finished:
                return
            self.finished = True
            self.run.status = status
            self.turn.status = status
            self.run.finished_at = now()
            self.run.duration_seconds = monotonic() - self.started
            self.run.error = error or (result.error if result else None)
            if self.run.planning and self.run.planning["status"] in ("running", "routing"):
                self.run.planning["status"] = (
                    "cancelled" if status == "cancelled" else "interrupted"
                )
            if (
                self.run.planning
                and self.run.planning.get("router")
                and self.run.planning["router"]["status"] == "running"
            ):
                self.run.planning["router"]["status"] = (
                    "cancelled" if status == "cancelled" else "interrupted"
                )
            self.run.recording_status = "partial" if self.failed else "complete"
            self.session.updated_at = now()
            records = []
            for record in [*self.invocations.values(), *self.tools.values()]:
                if record.status == "running":
                    record.status = status if status != "completed" else "interrupted"
                    record.finished_at = self.run.finished_at
                    record.error = self.run.error
                    if isinstance(record, ModelInvocation):
                        record.duration_seconds = (
                            record.finished_at - record.started_at
                        ).total_seconds()
                records.append(record)
            usage_rows = [row.usage for row in self.invocations.values()]
            if usage_rows:
                totals = {}
                for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    values = [getattr(u, field) if u else None for u in usage_rows]
                    totals[field] = sum(values) if all(v is not None for v in values) else None
                self.run.usage = TokenUsage(**totals)
                self.run.usage_complete = all(v is not None for v in totals.values())
            if result:
                self.run.model_calls, self.run.tool_calls = result.model_calls, result.tool_calls
                if status == "completed" and self.policy.mode == "full":
                    self.turn.final_response = result.response
            if status == "cancelled":
                self.sequence += 1
                records.append(
                    RecordedEvent(
                        run_id=self.run.id,
                        sequence=self.sequence,
                        type="run_cancelled",
                        payload={
                            "type": "run_cancelled",
                            "run_id": self.run.id,
                            "agent": self.session.agent_name,
                            "model_calls": self.run.model_calls,
                            "tool_calls": self.run.tool_calls,
                        },
                    )
                )
            clean_history = None
            if history is not None and status == "completed" and self.policy.mode == "full":
                data, changed = self.policy.clean([m.model_dump(mode="json") for m in history])
                if changed:
                    self.session.content_redacted = True
                    self.session.restorable = False
                clean_history = (self.session.id, [Message.model_validate(m) for m in data])
            try:
                cleaned = [self.sanitized(r) for r in (*records, self.turn, self.run)]
                await self.repository.save(*cleaned, self.session, history=clean_history)
            except (StorageError, ValueError, TypeError):
                self.failed = True
                self.run.recording_status = "failed"
                self.warning = "recording_finalization_failed"

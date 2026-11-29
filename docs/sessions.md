# Sessions, recording and replay (M4)

Persistence is optional and agent-independent. Install `yourmeow[sessions]` for SQLite
(`aiosqlite>=0.22,<0.23`). Memory storage, record models, export and inspection do not
import LangGraph, LiteLLM or FastAPI. Executing a recorded agent currently requires an
injected runtime supporting `ExecutionContext`; the direct M1/M2 completion path remains
unchanged. Both `agent.run()` and `agent.stream()` are observed at the same model/tool
boundaries. Recording does not require a UI or consumption of streaming events.

```text
YourMeow → AgentRuntime → ExecutionBackend / ToolExecutor
                 │ normalized ExecutionContext observer
                 ▼
           SessionRecorder → RecordingPolicy → SessionRepository
                                                    ├─ MemoryRepository
CLI / Studio → SessionService                       └─ SQLiteRepository
Exports / read-only replay ← Repository
```

## Public API

Inside an async application, with your existing runtime-equipped agent:

```python
from yourmeow.sessions import RecordingPolicy, SessionService
from yourmeow.sessions.sqlite import SQLiteRepository
from yourmeow.sessions.export import export_session, replay

repository = SQLiteRepository("~/.yourmeow/sessions.sqlite3")
service = SessionService(repository)
await service.start()
try:
    handle = await service.create(
        "my-agent", agent.config.name, policy=RecordingPolicy(mode="full")
    )
    execution = service.execution(handle, agent, "Hello")
    result = await execution.run()
    print(result.status, execution.recording_status, execution.warning)
    async for event in service.execution(handle, agent, "A follow-up").stream():
        print(event.type)
    data = await export_session(repository, handle.session.id)
    async for historical_event in replay(repository, result.run_id):
        print("RECORDED", historical_event.type)
finally:
    await service.aclose()
```

The application owns agent/backend cleanup. Cancel and await active execution tasks before
closing the service. A `RecordedExecution` is one-shot. A `SessionHandle` contains live
context; `service.attach(id)` restores retained context after reconnect/restart. Full
session context is reread before each new recorded execution, avoiding stale attachments.
An optional task is created explicitly with `service.create_task(session_id, objective=...,
constraints=...)` and associated via `service.execution(..., task_id=...)`. No task inference
occurs. Session metadata can be updated through typed `Session` records and `repository.save`.
Use `service.rename(id, title)` or `archive=True` for simple lifecycle changes.

`SessionRepository` defines asynchronous `open`, `save`, `get`, `list`, `begin`, `history`,
`delete`, `recover`, `acquire_writer`, and `aclose`. Tables are a closed set of typed record
collections; arbitrary SQL/table names are not accepted. `save(*records, history=...)` is
an atomic batch. `begin` atomically allocates the next turn sequence and reserves the
session's sole running execution. `list` supports offset/limit pagination (1–1000),
parent filtering and session agent filtering. `MemoryRepository` provides isolated copies
and an asyncio lock. SQLite uses parameterized SQL and an asynchronous worker connection.

## Records and SQL schema

Record schema version remains **1.0**. SQLite now uses `PRAGMA user_version=2`: initial
M4 tables are created by 0→1, then M4.5 adds preference tables through transactional 1→2
migration under the existing writer lease. Existing session records are preserved. Unknown
schema versions are rejected; no destructive automatic schema replacement occurs. See
[preferences](preferences.md) and [migration SQL](preferences-schema.sql).

- `Session`: agent identity, title, policy/mode, UTC timestamps, active/archive status,
  restoration/redaction flags and metadata.
- `Task`: optional explicit objective/constraints/outcomes and status.
- `Turn`: ordered user interaction, optional task, run ID, retained final output and status.
- `Run`: original runtime ID, agent version, safe model/runtime configuration, prompt/schema
  fingerprints, timestamps, status, invocation counts, usage and recording outcome.
- `ModelInvocation`: sequence, actual ordered input context and tool schemas when permitted,
  normalized completion, requested/reported model, finish reason, prompt/schema fingerprints,
  duration, observed TTFT, usage and status.
- `ToolExecution`: internal execution ID, invocation ID, original provider call ID, tool name,
  retained arguments/result, duration, status/error. Provider call IDs are never global keys.
- `RecordedEvent`: original event ID, ordered run sequence, UTC timestamp, node, invocation/tool
  correlation and normalized payload. Large model request/completion fields reside in invocation
  records; final event payloads omit complete graph message history.
- `messages`: ordered active-context messages, with originating turn association. Execution
  history is retained separately in turns, invocations and events.

The actual executable DDL is in [`sessions-schema.sql`](sessions-schema.sql). Foreign keys
cascade session deletion through child records. Indexes cover agent listing, session turns,
session runs, tool lookup and ordered invocation/event sequences. A partial unique index
permits one running run per session. Successful terminal records and context updates commit
atomically. Failed, cancelled and limit-exceeded runs never change active model context.

## SQLite lifecycle and recovery

Default path is `~/.yourmeow/sessions.sqlite3`; it is used only when the caller explicitly
constructs/configures SQLite. Studio requires `--session-db` to offer persistent recording.
New database files are chmod 0600 on POSIX; newly created data directories use 0700.
SQLite foreign keys, WAL and a 5000 ms busy timeout are enabled. WAL/foreign-key behavior,
lock failures, rollback and reopen are tested. Related writes are serialized through one
connection/async lock. A local OS file lock (`DATABASE.lock`) permits **one execution-service
process per database**, with concurrent independent sessions inside that process. Inspection,
export and replay can open separate repository connections without becoming execution owners.
Do not share one repository object between multiple session services.

After obtaining the writer lease, startup marks abandoned `running` runs, turns, invocations
and tool executions `interrupted`. Existing traces remain unchanged: recovery does not
fabricate runtime events. No model/tool is resumed or repeated. An interrupted tool may
have performed external side effects; its status does not prove otherwise. Graceful Studio
shutdown and WebSocket disconnect cancel/await active tasks and finalize recording.

## Recording policy and credentials

- **off**: no execution records are saved; temporary live conversation context still works.
- **metadata**: IDs, safe configurations, fingerprints, timestamps, counts, usage, durations
  and sanitized error categories; no message text, assistant completions, arguments, tool
  outputs or active-context messages. Reopened sessions are read-only.
- **full**: structured input/output context, tool requests/results and runtime events,
  subject to redaction. Only successful complete protocol sequences become active context.

Persistent recording is opt-in. A session's mode is fixed at creation; changing Studio's
selector affects only new chats. No credentials are sent to the frontend. API keys are
excluded by ModelConfig serialization; the recorder also removes known per-agent secrets
and current `*_API_KEY`/`*_API_TOKEN` environment values without changing the environment.
Default sensitive dictionary fields include api_key, authorization, password, secret,
access_token and refresh_token. JSON embedded in tool-message text is redacted structurally.
Bearer/key/credential-assignment patterns and configurable regex patterns cover known free
text forms. Extend `RecordingPolicy(sensitive_fields=..., patterns=..., secrets=(SecretStr(...),))`.
Secret literals are runtime-only and excluded from policy serialization/repr. Redaction
runs **before** repository writes, including the initial user turn and exports' source data.

Generic redaction cannot guarantee detection of all sensitive free-form content. It is not
an anonymization guarantee. Any content redaction marks the saved session non-restorable;
its historical data remains inspectable, but reopening cannot silently continue with altered
original context. The existing live handle can continue its unredacted in-memory history.
Metadata sessions similarly have live context only until disconnect. Fingerprints use SHA-256
of canonical, credential-filtered JSON; they identify content but do not anonymize it or
make provider sampling/model versions/tool side effects reproducible.

## Failure and recording semantics

Runs/turns are created before model execution. Initial repository/reservation failures stop
the request before calling models/tools. Each observer event is awaited and persisted in
order; there is no unbounded queue, background flusher or silent event dropping. Duplicate
event IDs are ignored within the recorder. This is normal-operation deduplication, not
exactly-once distributed execution or tool-side-effect idempotency.

A later storage/serialization failure disables per-event writes for that recorder, exposes
`execution.warning`, and lets agent execution continue. Finalization attempts one atomic
write of available records/context: `partial` if earlier events were lost, `failed` if that
write also fails. Successful execution and successful recording are separate outcomes. Studio
shows a recording warning rather than claiming the run was saved. If terminal persistence
fails, the previous running record can be marked interrupted at next startup. No buffered
terminal events are silently abandoned. Cancellation propagates; finalization is shielded.
Running synchronous threads and provider-side inference may outlive client cancellation.

## Exports and safe replay

`export_session(repository, id)` and `export_run(repository, id)` return versioned JSON-native
records. `json_export` produces canonical JSON; `invocation_jsonl` emits one versioned row per
model invocation with session/turn/run/agent IDs, requested configuration, provenance,
normalized inputs/outputs, metrics, policy and completeness. Missing values are `null`, not
invented zero. Run usage totals are null per token field if any invocation lacks that field;
`usage_complete` identifies complete totals. No inferred prices or quality/preference labels.
Exports contain only data retained under the original recording policy.

`replay(repository, run_id)` is a read-only historical event iterator. It accepts no backend
or tool registry, performs no inference, executes no functions and does not change original
records. It does not resume execution. Missing/redacted content stays missing/redacted.
Recorded outputs may be wrong and must not be assumed suitable for training.

`repository.delete(session_id)` atomically removes associated logical records; active runs
must first stop. `service.cleanup(retention_days=N)` is an explicit retention action, disabled
unless called. There is no scheduler or default data deletion. Logical deletion cannot
promise forensic erasure from pages, WAL, backups or previous exports.

## Studio and CLI

See [Studio](studio.md) and the independent NegoCat README for exact commands. Session REST
endpoints cover list/create/detail/update/delete, turns, runs, events and JSON/JSONL exports.
IDs are validated UUIDs; bodies/pagination are validated. The existing WebSocket protocol adds
`recording_mode` to `start_conversation` (default off) and `attach_session` with conversation_id.
Cancel still requires the originating connection's active run ID. Separate connections cannot
start concurrent runs for one session. A disconnect cancels its run, discards temporary/live
handles, and retains recorded history/traces. Reload reconnects and attaches the last saved
session ID (only the ID and theme are stored in localStorage, never transcripts/keys).

Historical UI traces are reconstructed from saved event payloads, never Markdown. They are
labelled recorded historical data. Missing/redacted context is view-only; no automatic resume.
The server remains localhost-only with explicit origins and mutation-origin checks. IDs are
not authentication; this is trusted local development, not multi-tenant hosting.

[Actual verification, performance, screenshots and limitations](m4-verification.md).

Model-call deadline failures are retained as ordinary failed model invocation records with
`error=model_timeout`, unavailable response/usage where the provider did not supply them, and
separate IDs/sequences for any retry. A later successful retry does not erase the failed attempt.
`model_failed` and `model_retry` events retain safe error categories and measured durations under
the existing recording policy. Metadata/off modes do not gain private input or output capture.

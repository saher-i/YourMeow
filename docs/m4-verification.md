# YourMeow M4 — implementation and verification report

Completed locally on 2026-11-25 (verification timestamps also fall on 2026-11-26 UTC).
No commit, push, tag, release, publishing, deployment, cloud inference, model download,
or inference-server installation/start/stop was performed. Only owned local Studio/browser
verification processes were started and stopped. Existing LM Studio was left running.
Both repositories were clean before implementation; existing history was preserved.

## Delivered

Optional, provider-independent session management with in-memory and asynchronous SQLite
repositories; typed session/task/turn/run/model/tool/event records; shared recording for
streaming and non-streaming runtime execution; explicit policies/redaction/provenance;
valid conversation restoration; failure/cancellation/interruption states; retention/deletion;
versioned JSON/JSONL export; read-only offline replay; persistent Studio conversations and
NegoCat CLI consumers. The monochrome design and M1–M3.5 interfaces remain intact.

```text
NegoCat (independent package)
      ↓
YourMeow → LangGraphRuntime → ExecutionBackend / ToolExecutor
                 ↓ optional ExecutionContext observer
           SessionRecorder → RecordingPolicy → SessionRepository
                                                  ├─ MemoryRepository
Studio / CLI → SessionService                     └─ SQLiteRepository
Offline replay / JSON / JSONL ← repository records
```

No SQL was introduced into LangGraph, LiteLLMBackend or ToolExecutor. The backend contract
is unchanged. RuntimeEvent gained optional normalized request/completion instrumentation,
event IDs and UTC timestamps; only observer-enabled calls capture private model inputs.
Ordinary Studio event frames exclude these private request fields and complete graph state.

## Schema, public API and examples

[Actual SQL DDL](sessions-schema.sql), [public APIs/lifecycle/privacy](sessions.md),
[Studio startup](studio.md). The eight tables are sessions, tasks, turns, runs, messages,
model_invocations, tool_executions, runtime_events. Relational IDs/FKs/indexes accompany
versioned typed JSON payloads; this is not one opaque session blob. Messages preserve the
complete assistant/tool protocol and origin turn. Optional tasks are explicit, never inferred.

Public entry points: `SessionService`, `SessionHandle`, `RecordingPolicy`, `SessionRecorder`,
`SessionRepository`, `MemoryRepository`, `SQLiteRepository`, typed records and storage errors.
`service.create/attach/execution/rename/create_task/cleanup/aclose`; execution `.run/.stream`
with a separate `.recording_status/.warning`; repository pagination/filtering/batches; export
and replay functions. See sessions.md for an executable async usage pattern with your agent.

Actual synthetic bill-conversation artifacts (including incorrect model outputs):

- [Complete recorded session JSON](examples/m4-session.json).
- [Complete corrected savings run JSON](examples/m4-run.json).
- [One record per model invocation, JSONL](examples/m4-invocations.jsonl).
- [Reproducible benchmark measurements](examples/m4-benchmark.json).

## Actual verification

These commands were executed; numbers below are observed results, not intended coverage.

```text
YourMeow .venv/bin/python -m pytest -q
111 passed, 1 skipped

YourMeow .venv311/bin/python -m pytest -q
111 passed, 1 skipped

YourMeow .venv-base/bin/python -m pytest -q
10 passed, 7 skipped

NegoCat .venv/bin/python -m pytest -q
9 passed

YourMeow .venv/bin/python -m ruff check .
All checks passed!
YourMeow .venv/bin/python -m ruff format --check .
54 files already formatted

apps/studio npm test
Test Files  3 passed (3)
Tests  25 passed (25)

apps/studio npm run format:check
All matched files use Prettier code style!

apps/studio npm run test:e2e
5 passed (5.2s)

apps/studio STUDIO_LIVE=1 npm run test:e2e
2 passed (7.8s)

apps/studio npm run build
✓ 2404 modules transformed.
dist/assets/index-X9ruL98p.css 29.08 kB (gzip 6.76 kB)
dist/assets/index-Dmnbee2r.js 429.72 kB (gzip 131.70 kB)
✓ built in 179ms

YourMeow .venv/bin/python -m build
Successfully built yourmeow-0.1.0.tar.gz and yourmeow-0.1.0-py3-none-any.whl
NegoCat .venv/bin/python -m build
Successfully built negocat-0.1.0.tar.gz and negocat-0.1.0-py3-none-any.whl

NegoCat .venv-wheel/bin/python -m pip check
No broken requirements found.
NegoCat .venv/bin/python -m pip check
No broken requirements found.
```

Both wheels were locally reinstalled into NegoCat's `.venv` and `.venv-wheel`; the base
framework wheel was installed in `.venv-base`. NegoCat resolves YourMeow from
`.venv/lib/python3.13/site-packages/yourmeow/__init__.py`, not an import-path workaround.
The current macOS hidden-editable-.pth issue is avoided through regular local wheels.
The base suite and explicit blocked-import test verify inspection/memory/mock independence
from LiteLLM, LangGraph, FastAPI and aiosqlite. The one full-suite skip is an opt-in live
provider test; no credentials/model server are required for default tests. CI was extended
for sessions-only, runtime+sessions and full optional dependency combinations; CI itself
was not remotely run or pushed.

Verified versions:

| Component | Verified |
|---|---|
| Python | 3.11.15, 3.13.12 |
| LangGraph | 1.2.24 |
| LiteLLM | 1.106.12 |
| aiosqlite | 0.22.1 |
| FastAPI | 0.165.0 |
| Pydantic | 2.14.4 |
| Node / npm | 25.8.0 / 11.11.0 locally; existing CI targets Node 24 |
| Browser | Installed Google Chrome, Playwright 1.65.1 |

Tests exercise actual StateGraph execution, full/multi-tool/multi-round recording, repeated
provider call IDs, exact input context, ordered events, terminal deduplication, unknown usage,
policy enforcement, redaction of JSON tool messages and secrets, atomic rollback, WAL/FKs,
locking, database reopening/schema rejection, concurrent independent sessions, interrupted
record recovery, early stream close, cancellation during model/tool execution and terminal
persistence, partial recording failure, explicit retention, safe replay and consumer CLI.

Browser tests cover new recording modes, reload, restored tool cards/traces, continued
context, rename/export/delete, metadata read-only views, temporary isolation, mobile saved
history, themes, Markdown safety, scrolling and existing cancellation/error flows.

## Actual LM Studio sequence and limitations

Provider `lmstudio`; model `liquid/lfm2.5-1.2b`; endpoint `http://127.0.0.1:1234/v1`.
All live session tests used `/private/tmp/yourmeow-m4-live/sessions.sqlite3` or automatically
created temporary verification databases, never the user's normal session database.

1. Started NegoCat Studio with SQLite available; explicitly selected full recording.
2. Sent `My internet bill is $90 per month.` The small model invented target_bill=0 and
   requested calculate_savings(90,0); actual recorded result was 90 monthly / 1080 annual.
3. Sent `Calculate my savings if it drops to $65. Use calculate_savings.` The model supplied
   (65,0), producing actual recorded result 65 monthly / 780 annual. The framework did not
   replace these arguments/results or pretend the requested calculation had succeeded.
4. Made **one explicit correction**, current_bill=90, target_bill=65. The model requested
   those exact arguments. The registered Python tool returned 25 monthly / 300 annual.
   The subsequent recorded model input contains the matching role=tool result and original
   assistant tool-call ID. The model then described the correct savings.
5. Browser refresh restored all three turns, historical cards and trace selection.
6. Stopped and restarted Studio against the same SQLite file, leaving LM Studio running.
   Reopened the recorded session, then asked `What was my original bill and target bill?`.
   The saved protocol history was in the new model input; the model answered $90 and $65.
7. Exported four turns, four runs, seven model invocations and three actual tool executions.
8. Replayed the corrected run's 128 events with network connections forbidden. Its exported
   representation was unchanged afterward; replay received no backend or executable registry.
9. Deleted the verification session through REST. Direct SQL checks found zero associated
   sessions/tasks/turns/runs/messages/invocations/tools/events. Other dedicated verification
   sessions were also deleted. Exports were intentionally retained as report evidence.

Corrected recorded tool execution:

```json
{
  "run_id": "16b0d13c-e4f4-49e1-b7c5-a796c50968b1",
  "execution_id": "7bb4c86b-425a-56e6-8b97-d5667076c2e3",
  "tool_call_id": "192246391",
  "name": "calculate_savings",
  "arguments": {
    "current_bill": 90,
    "target_bill": 65
  },
  "output": {
    "annual_savings": 300,
    "monthly_savings": 25
  }
}
```

Additional live checks:

```text
Recording off: session export returned 404; no persistent session record.
Metadata: completed, 43 events, no transcript and zero saved active-context messages.
Cancelled: cancelled model invocation/run, 3 retained events, zero active-context messages.
Unavailable endpoint (127.0.0.1:1): failed / ProviderUnavailableError, 3 retained events,
                                      zero active-context messages.
```

The unavailable endpoint test did not stop the user's LM Studio process. Client task/stream
cancellation was verified; provider-side generation cancellation remains unverified.

`NegoCat .venv/bin/python examples/verify_sessions.py --provider lmstudio --model
liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1` also passed against the final installed
wheel: non-streaming and streaming each completed two model calls and one actual savings
tool, with correct 25/300 output in the subsequent model request. They recorded respectively
10 and 65 events; reopen, offline replay and cascading deletion passed for each.

## Performance baseline

Python 3.13.12 on this Mac; deterministic offline model → synchronous arithmetic tool →
model. For **each mode and execution path**, 3 warm-up runs then 30 measured runs; separate
new session per run. Session creation is outside the timer; execution reservation, graph,
awaited event writes and terminal recording are inside. Durations are milliseconds. p95 is
the sorted empirical sample at floor(.95*(n−1)), not a fitted distribution.

| Path | Mode | Median ms | p95 ms | Median overhead ms | Events/run | DB + WAL bytes |
|---|---|---:|---:|---:|---:|---:|
| Non-streaming | off | 2.729 | 2.829 | 0.000 | not recorded | 0 |
| Non-streaming | metadata | 8.676 | 9.115 | 5.947 | 10 | 4,607,624 |
| Non-streaming | full | 9.586 | 10.048 | 6.857 | 10 | 4,910,656 |
| Streaming | off | 3.233 | 3.425 | 0.000 | not recorded | 0 |
| Streaming | metadata | 20.447 | 22.049 | 17.214 | 39 | 5,402,296 |
| Streaming | full | 21.712 | 22.192 | 18.479 | 39 | 6,024,888 |

DB+WAL size was measured before closing after all 33 runs, including warm-ups; it is not
per-run payload size and includes WAL page history. SHM/lock files are excluded. Off creates
no database. Sparse non-streaming records have 10 events; character-delta simulated streaming
has 39. Awaited SQLite writes introduce measurable backpressure; no queue or storage-lock
failures were observed in this benchmark. Longer transcripts, real token rates, different
filesystems and concurrent loads require new measurements. These are a baseline, not a
claim of negligible cost or readiness for a real-time audio deadline.

Reproduce from YourMeow:

```sh
.venv/bin/python -m examples.benchmark_sessions --samples 30
.venv/bin/python -m examples.benchmark_sessions --samples 30 --stream
```

## Screenshots of actual execution

- [Full-recording control](screenshots/m4-recording-settings.png).
- [Live restored savings tool card and historical run trace](screenshots/m4-live-restored-trace.png).
- [Conversation after application restart and follow-up](screenshots/m4-live-restarted.png).
- [Offline two-tool restoration and trace](screenshots/m4-restored-trace.png).
- [Saved sidebar, dark monochrome theme](screenshots/m4-saved-sidebar-dark.png).
- [Mobile saved-history drawer](screenshots/m4-mobile-saved.png).

## Decisions, deviations and remaining limits

- Recording stays optional. Framework base dependencies remain Pydantic only; sessions adds
  aiosqlite only. No heavyweight ORM, storage code in orchestration, hidden global session,
  checkpoint database, LLM task inference, evaluation label or training consumer was added.
- Direct M1/M2 calls are preserved. Recorded execution requires a runtime supporting the new
  optional ExecutionContext. Custom runtimes must implement that observer contract to record.
- One execution-service process per SQLite database is enforced with a local OS writer lease.
  Read-only inspection/export does not acquire the lease. Windows lock handling exists but
  was not verified; POSIX/macOS behavior was tested. This is not a distributed storage service.
- Writes are awaited rather than buffered. Initialization failure stops execution; later
  persistence failures are distinct observable recording outcomes. There is no exactly-once
  distributed guarantee. Terminal persistence completes under shielding even if cancellation
  arrives after the model/graph has already completed; that actual completed run stays completed.
- Full active context commits only for successful runs; failed/cancelled/limited executions
  remain in execution history. Recovery marks abandoned records interrupted without resuming.
  Graceful restart is live-verified; crash recovery is unit-tested with orphan running records.
  Abrupt power loss/filesystem corruption and external side effects are not independently tested.
- Metadata-only and redacted sessions reopen read-only. Generic free-text redaction is best
  effort, not guaranteed anonymization. Fingerprints do not promise full reproducibility.
  SQLite deletion removes logical rows, not forensic traces/backups/exports.
- Frontend assets remain a separate local Vite build; Python wheels do not bundle Node tooling
  or UI assets. The NegoCat launcher uses the adjacent build or explicit --frontend-dir.
- Sidebar currently retrieves up to 1000 session entries; REST supports pagination. Very large
  histories/load, multiple server processes, public hosting and authentication are out of scope.
- Local 1.2B model behavior is unreliable with implicit context/arguments, as preserved above.
  Ollama/cloud providers were not live-tested for M4. No model-specific fallback or retry-until-
  success logic was introduced. Sync threads and server-side inference may outlive cancellation.

## Exact startup and CLI commands

The current consumer environment already has the rebuilt wheels installed. Build frontend
assets after frontend edits, then start from NegoCat:

```sh
cd /Users/kitty333/Desktop/YourMeow/apps/studio
npm ci
npm run build
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3 --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
```

Open http://127.0.0.1:8000 and select full recording for a new saved chat. `--mock` gives an
explicit offline echo backend; it does not fabricate tool-assisted answers. See the NegoCat
README for stable wheel rebuilding/installing and all session commands. Common operations:

```sh
python examples/chat.py --runtime --recording full --session-db ~/.yourmeow/sessions.sqlite3 --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
python examples/sessions.py --session-db ~/.yourmeow/sessions.sqlite3 list
python examples/sessions.py --session-db ~/.yourmeow/sessions.sqlite3 chat --session SESSION_ID --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
python examples/sessions.py --session-db ~/.yourmeow/sessions.sqlite3 export SESSION_ID --format jsonl
python examples/sessions.py --session-db ~/.yourmeow/sessions.sqlite3 replay RUN_ID
```

## Next milestone: M5

Use SessionService/ExecutionContext for voice turns; preserve provisional/final response
separation and link audio timing to run/model/tool IDs. Measure recorder backpressure under
actual token/audio rates before adding a bounded queue. Keep STT/TTS/VAD adapters optional,
propagate interruption/cancellation, and retain the distinction between observed execution,
recording completeness and provider-side cancellation. No voice components were implemented.

## Files added and modified

### YourMeow

This report itself is `docs/m4-verification.md`.

Modified:

- `.github/workflows/ci.yml`
- `.gitignore`
- `README.md`
- `apps/studio/playwright.config.ts`
- `apps/studio/src/App.test.tsx`
- `apps/studio/src/App.tsx`
- `apps/studio/src/components/Trace.tsx`
- `apps/studio/src/state.ts`
- `apps/studio/src/styles.css`
- `apps/studio/src/types.ts`
- `apps/studio/src/useStudio.ts`
- `docs/architecture.md`
- `docs/runtime.md`
- `docs/studio.md`
- `pyproject.toml`
- `tests/fixtures/studio_host.py`
- `yourmeow/core/agent.py`
- `yourmeow/runtime/__init__.py`
- `yourmeow/runtime/graph.py`
- `yourmeow/runtime/models.py`
- `yourmeow/studio/protocol.py`
- `yourmeow/studio/server.py`

Added:

- `apps/studio/e2e/sessions.spec.ts`
- `docs/examples/m4-benchmark.json`
- `docs/examples/m4-invocations.jsonl`
- `docs/examples/m4-run.json`
- `docs/examples/m4-session.json`
- `docs/screenshots/m4-live-restarted.png`
- `docs/screenshots/m4-live-restored-trace.png`
- `docs/screenshots/m4-mobile-saved.png`
- `docs/screenshots/m4-recording-settings.png`
- `docs/screenshots/m4-restored-trace.png`
- `docs/screenshots/m4-saved-sidebar-dark.png`
- `docs/sessions-schema.sql`
- `docs/sessions.md`
- `examples/benchmark_sessions.py`
- `tests/test_session_storage.py`
- `tests/test_sessions.py`
- `tests/test_studio_sessions.py`
- `yourmeow/sessions/__init__.py`
- `yourmeow/sessions/export.py`
- `yourmeow/sessions/memory.py`
- `yourmeow/sessions/models.py`
- `yourmeow/sessions/policy.py`
- `yourmeow/sessions/recorder.py`
- `yourmeow/sessions/repository.py`
- `yourmeow/sessions/service.py`
- `yourmeow/sessions/sqlite.py`
- `yourmeow/studio/sessions.py`


### NegoCat

Modified:

- `.gitignore`
- `README.md`
- `examples/chat.py`
- `examples/studio.py`

Added:

- `examples/sessions.py`
- `examples/verify_sessions.py`
- `tests/test_sessions.py`


## References reviewed

EvaClaw's nous sessions/store/models/episodes, core audit/state/loop and Hermes bus/desktop
were reviewed for boundaries, session lifecycle and event patterns; no AGPL source was copied.
Its semantic memory/consolidation mechanisms were deliberately outside this milestone.
Current aiosqlite, FastAPI and LangGraph documentation was consulted through Context7.

- [aiosqlite documentation](https://aiosqlite.omnilib.dev/en/stable/)
- [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/)
- [LangGraph streaming](https://docs.langchain.com/oss/python/langgraph/streaming)
- [EvaClaw reference](https://github.com/happyApe/evaclaw/tree/main)

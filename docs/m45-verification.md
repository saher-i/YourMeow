# M4.5 implementation and verification · 2026-11-26

Preference Lab is implemented and verified locally. This report distinguishes deterministic
tests, actual local inference and remaining limitations. All browser labels created during
verification are explicitly **synthetic test selections**, not genuine human judgments or
training-quality labels. No user database was used, no models were downloaded, no paid cloud
requests were made, and nothing was committed, tagged, pushed, published or publicly deployed.

## Delivered functionality

- Reusable typed preference records, model-only CandidateGenerator and PreferenceService.
- Custom prompt/history or exact recorded invocation input, including original-versus-new.
- Two independently configured sequential requests with identical canonical messages/tools.
- Structured proposed tool calls without executing registered functions or agent graphs.
- Memory and SQLite storage, migration 1→2 preserving actual M4 records and writer policy.
- Stable randomized blind display order, UUID-based human labels, tie/neither/skip, rationale,
  generic tags, conflict detection and retained label revisions.
- Generation status, cancellation, failed-candidate regeneration with new historical identity.
- Dataset overview, filtering/pagination, rename/description edits and confirmed deletion.
- Native structured JSONL, conservative text-only conversational DPO JSONL and exclusion counts.
- Monochrome responsive Studio Preference Lab, provenance after labeling, reload/restart recovery.
- Programmatic example independent of Studio, consumer-level safety test and audited NegoCat
  verification example. Existing chat/runtime/session/replay paths remain intact.

## Final architecture and schema

```mermaid
flowchart TD
    Invocation[M4 exact invocation or explicit custom context] --> Service[PreferenceService]
    Service --> Generator[CandidateGenerator]
    Generator --> Backend[ExecutionBackend.run / LiteLLM or mock]
    Backend --> Pair[Two normalized candidates]
    Pair --> UI[Blind Preference Lab / Python application]
    UI --> Human[Explicit human label by candidate UUID]
    Human --> Repository[PreferenceRepository]
    Service --> Repository
    Repository --> Memory[Memory adapter]
    Repository --> SQLite[SQLite adapter sharing M4 connection and lease]
    Repository --> Native[Native JSONL with provenance and structured tools]
    Repository --> DPO[Eligible text-only DPO JSONL]
```

The runtime, LiteLLM connector and ToolExecutor were not rewritten. CandidateGenerator calls
the existing backend directly and has no runtime/tool-executor dependency. Generic Studio
registration supplies a backend facade; NegoCat remains an independent consumer.

SQLite `user_version=2` adds five tables to the eight M4 tables. Each record has a typed
schema-1.0 JSON payload with explicit relational keys/indexes. The actual DDL is maintained
in [sessions-schema.sql](sessions-schema.sql); [preferences-schema.sql](preferences-schema.sql)
is the additive migration. Source session/invocation foreign keys cascade derived examples;
dataset/example/candidate/comparison foreign keys cascade dependent data. Labels are unique
per comparison and update transactionally using the expected revision.

The migration test reconstructs the actual schema-v1 database from M4's schema constant,
inserts the existing synthetic M4 session export, then checks every existing table's row
count and complete protocol history after migration. It also tests writer-lease contention,
failure rollback and reopening. No reset/delete migration is used.

Public APIs and the complete example are documented in [preferences.md](preferences.md)
and [examples/preferences.py](../examples/preferences.py). Memory inspection requires only
base dependencies; SQLite adds the existing sessions extra. No new preference extra or
training library is needed.

## Actual verification environment

| Component | Verified version |
| --- | --- |
| Python | 3.13.12 and 3.11.15 |
| YourMeow / NegoCat | 0.1.0 local builds |
| Pydantic | 2.14.4 |
| aiosqlite | 0.22.1 |
| FastAPI | 0.165.0 |
| LangGraph | 1.2.24 |
| LiteLLM | 1.106.12 |
| Pytest / Ruff | 9.2.0 / 0.17.6 |
| Node / npm | 25.8.0 / 11.11.0 |
| React / TypeScript / Vite | 19.3.1 / 7.0.2 / 8.3.8 |
| Vitest / Playwright | 4.1.12 / 1.65.1 |
| Live provider | LM Studio, http://127.0.0.1:1234/v1 |
| Live model | liquid/lfm2.5-1.2b |

Browsers used installed Google Chrome through headless Playwright. CI retains offline
Chromium verification. No cloud provider or different-model/checkpoint comparison was
live-tested. There was no Ollama live test for this milestone.

## Actual command results

From the YourMeow checkout:

```text
$ .venv/bin/python -m pytest -q
147 passed, 1 skipped in 3.15s
$ .venv311/bin/python -m pytest -q
147 passed, 1 skipped in 3.31s
$ .venv-base/bin/python -m pytest -q
23 passed, 28 skipped in 0.32s
$ .venv/bin/python -m ruff check .
All checks passed!
$ .venv/bin/python -m ruff format --check .
69 files already formatted
$ .venv/bin/python -m pip check
No broken requirements found.
```

The base-environment skips correspond to absent optional runtime/SDK/web/storage packages.
An additional subprocess explicitly blocks SDK/runtime/web/aiosqlite/jsonschema imports and
successfully creates/inspects memory preferences. The full-suite skip remains opt-in live
integration, not a silently omitted failing regression.

NegoCat tests used the newly installed YourMeow wheel, not stale editable source:

```text
$ .venv/bin/python -m pytest -q
10 passed in 1.86s
$ .venv/bin/python -m ruff check .
All checks passed!
$ .venv/bin/python -m ruff format --check .
17 files already formatted
```

From `YourMeow/apps/studio`:

```text
$ npm test
Test Files  4 passed (4)
Tests       30 passed (30)
$ npm run format:check
All matched files use Prettier code style!
$ npm run build
vite v8.3.8 building client environment for production...
✓ 2405 modules transformed.
dist/index.html                   0.45 kB │ gzip: 0.28 kB
dist/assets/index-DIMbeQSC.css    40.80 kB │ gzip: 8.91 kB
dist/assets/index-UhfXhPjx.js    460.94 kB │ gzip: 139.13 kB
✓ built in 145ms
$ npm run test:e2e
7 passed (11.1s)
$ STUDIO_LIVE=1 npm run test:e2e
2 passed (7.2s)
```

The seven offline browser tests include all five existing chat/session browser tests and
two new full preference journeys. The two existing live chat tests covered actual tools,
multi-turn context, cancellation and an unreachable model endpoint. Additional preference
live browser checks below used dedicated Playwright scripts and persisted evidence, not
mocked frontend responses.

Both packages built wheel and source distributions using `python -m build`:

```text
Successfully built yourmeow-0.1.0.tar.gz and yourmeow-0.1.0-py3-none-any.whl
Successfully built negocat-0.1.0.tar.gz and negocat-0.1.0-py3-none-any.whl
```

Both wheels were force-reinstalled into NegoCat's separate `.venv-wheel`; `pip check`
reported no broken requirements. Imports from `/private/tmp` resolved to that environment's
`site-packages/yourmeow/__init__.py` and `site-packages/negocat/__init__.py`; preference
SQLite imports also succeeded. NegoCat's active `.venv` similarly used its updated regular
wheel. The hidden macOS editable `.pth` workaround remains a local wheel installation,
without modifying sys.path.

## Deterministic coverage

Backend tests cover both repositories, exact context/tool equality, independent configs,
same-model requests, recorded original import, structured calls, forbidden executable tools
and forbidden runtime entry, failure/cancellation/timeout, source eligibility, immutable
historical candidates/order/context, writer contention, migration/rollback/reopen,
source cascades, revised labels and concurrent compare-and-swap edits.

Export tests verify strict orientation with reversed display order, ties/neither/skips,
incomplete/identical/duplicate outputs, incidental call-ID equality, tool preservation,
explicit DPO tool exclusions, redaction, credentials, synthetic exclusion and stable bytes.
API tests exercise actual async generation jobs and FastAPI/SQLite, not a mocked service.
Frontend tests cover source selection, separate configs, blind responses, UUID labeling,
revision edits, cancellation, exports and stale-request handling. Browser tests verify
actual rendered tool proposals, dark/mobile layout, failed-candidate regeneration and
refresh restoration. The independent Python example runs as a real subprocess in tests.

## Actual live preference evidence

All live data used `/private/tmp/yourmeow-m45-live/sessions.sqlite3`, separate from the
user's application database. The verification host was NegoCat's
`examples/verify_preferences.py --studio`; its audit wrapper records normalized backend
requests and counts actual executable tool invocations. It wraps the existing connector,
not a replacement LLM implementation. Instrumentation is confined to this example.

### Recorded input and tool-call proposals

1. A full-recording NegoCat chat received **“My current internet bill is $90 per month.”**
2. The actual source model incorrectly proposed target bill zero; the source runtime
   executed that tool once. This is source-chat behavior, outside candidate generation.
3. Preference Lab selected the exact first recorded invocation, retaining its system/user
   messages and three tool schemas. The original output was not included in new inputs.
4. Two sequential LM Studio completions used temperatures 0 and 0.8, with identical canonical
   context fingerprints, ordered messages and tool definitions.
5. Tool counter was **1 before and 1 after** both completions: **zero candidate tool executions**.
6. Both actual outputs proposed the same unsupported calculation:

```json
{"name":"calculate_savings","arguments":{"current_bill":90,"target_bill":0}}
```

The provider-generated IDs were `907215990` and `302014375`. Both text outputs said they
would calculate savings from $90 to $0. These poor actual outputs were preserved. No
clarifying response was fabricated and inference was not repeated until a preferred
response appeared. The automated browser chose the left UUID solely to verify identity
mapping, with `synthetic=true` and an explicit test-only rationale.

The export correctly excludes this pair as **identical_outputs**: differing correlation
IDs alone do not create a meaningful preference. See the actual
[request audit](examples/preferences-live/candidate-audit.json) and
[saved tool comparison](examples/preferences-live/recorded-comparison.json).

### Text-only comparison and export orientation

A separate custom prompt asked what information was needed before comparing offers. Tools
were explicitly disabled for both candidates. Temperatures differed and token limits were
64/256. Audit again found exactly two equivalent-input requests, no tool schemas, and no
additional tool executions.

The actual responses differed. One produced a longer checklist, redundantly asking for the
current bill despite it being present in context; the other ended partway through a speed
example because `finish_reason=length`. The output and finish reasons were preserved, not
corrected. This demonstrates infrastructure, not model answer quality.

The synthetic saved choice was candidate `c20ec205-618d-4db7-9107-a9db99176179`, and exported
chosen content was checked against that candidate's persisted normalized response. After
refresh and a full application restart, its chosen UUID and randomized order were unchanged.
The restarted host's audit showed **0 model requests and 0 tool executions** while restoring
the comparison. See [text request audit](examples/preferences-live/text-audit.json),
[persisted comparison](examples/preferences-live/text-comparison.json),
[actual native JSONL](examples/preferences-live/native.jsonl),
[actual DPO JSONL](examples/preferences-live/dpo.jsonl), and
[restart evidence](examples/preferences-live/restored-exports.json).

These files contain synthetic verification selections and are not a training dataset.
Default export excludes synthetic records. An explicit verification-only override produced:

```json
{
  "total_examples": 3,
  "total_comparisons": 3,
  "exported_strict_preferences": 1,
  "excluded_comparisons": 2,
  "exclusion_reasons": {"identical_outputs": 1, "skip": 1}
}
```

Both native and text-only DPO exported the eligible text pair. Native retains provenance,
IDs and the synthetic label; DPO is the documented three-field conversational convention.
The cancelled third comparison was skipped. Normal exports retain zero synthetic pairs.

### Cancellation, failure and deletion

A long candidate request was started and cancelled from the actual UI. Both candidate
records became cancelled. Only the first backend request had started; no second request or
tool execution began. See [cancellation audit](examples/preferences-live/cancellation-audit.json)
and [cancelled record](examples/preferences-live/cancelled-comparison.json). This establishes
task/candidate cancellation, not independently verified server-side inference termination.

Deterministic tests cover candidate connection failures, timeouts, partial success,
explicit regeneration, immediate cancellation and sanitized errors. The existing live
browser unreachable-endpoint test also passed. Cloud authorization/capability errors and
multi-provider equivalence were not live-tested.

The primary dataset was deleted through its confirmed UI control. Its independent source
session remained. A second synthetic dataset was derived from that source, then deleting
the source removed the derived context. Final direct SQL checks found **zero rows in all
five preference tables**. The owned source session was also absent. See
[deletion evidence](examples/preferences-live/deletion.json). Export copies retained here
are deliberate synthetic report artifacts, not hidden user-data copies.

## Actual screenshots

These are screenshots of the running application, not static mockups:

![Dataset overview](screenshots/preferences-live-overview.png)

![Blind comparison with unexecuted proposed tools](screenshots/preferences-live-blind.png)

![Saved candidate provenance](screenshots/preferences-live-provenance.png)

![Dark monochrome comparison](screenshots/preferences-live-dark.png)

Additional captures: [recorded invocation context](screenshots/preferences-recorded-context.png),
[export statistics](screenshots/preferences-live-export.png),
[cancelled generation](screenshots/preferences-live-cancelled.png),
[restored comparison after restart](screenshots/preferences-live-restarted.png), and
[390px responsive view](screenshots/preferences-live-mobile.png). Browser checks asserted
no horizontal overflow. Existing M4 screenshot baselines were preserved.

## Files added and modified

YourMeow additions:

- `yourmeow/preferences/{__init__,models,generator,repository,sqlite,service,export,schema}.py`
- `yourmeow/studio/preferences.py`
- `apps/studio/src/components/preferences/PreferenceLab.tsx` and its unit test
- `apps/studio/e2e/preferences.spec.ts`
- `tests/test_preferences.py`, `tests/test_studio_preferences.py`, `examples/preferences.py`
- `docs/preferences.md`, `docs/preferences-schema.sql`, this report, synthetic evidence under
  `docs/examples/preferences-live/`, and `docs/screenshots/preferences*.png`

YourMeow modifications: session memory deletion hooks and SQLite migration; Studio server,
protocol and mutation-origin handling; frontend App navigation, scoped preference styles,
source-session delete confirmation, Playwright live selection; offline host fixtures; README,
architecture/session/Studio/schema docs; CI adds the `studio,sessions,dev` dependency combination.
Base packaging dependencies remain unchanged.

NegoCat additions: `examples/verify_preferences.py`, `tests/test_preferences.py`.
NegoCat modification: README startup, verification and preference instructions. No generic
storage/connector/UI implementation was copied into NegoCat.

## Decisions, privacy and limitations

- Model-only completions preserve the M3 runtime boundary. Existing runtime/tools remain
  available for ordinary chat; candidate proposals cannot execute them.
- SQLite shares M4's lock/connection/OS writer lease. There is no second database writer,
  external job queue, ORM or new infrastructure dependency.
- Human labels are UUID-oriented and revisioned. Edits are conservatively marked non-blind
  after provenance becomes available. Synthetic test labels are explicitly distinguishable.
- Recording is full and explicit. Ineligible/redacted input is rejected rather than claimed
  exact. Known secrets are redacted before persistence; credential snapshots are excluded.
  Free-form secret detection is not guaranteed. Source deletion cascades derived copies;
  downloaded exports and forensic SQLite remnants are outside logical deletion guarantees.
- DPO export intentionally excludes tool-related contexts; native preserves them. There is
  no claim of universal chat-template/trainer compatibility or training readiness.
- Equivalent canonical input does not prove equivalent provider tokenization. The UI/report
  states that distinction. No fallback/truncation normalizer is added.
- Sequential requests and 500ms status polling favor a small local server; candidate text
  deltas are not streamed into the comparison cards. Generation continues across browser
  refresh and is cancelled on host shutdown. Abandoned jobs are marked cancelled on restart,
  never resumed. Pending comparisons remain pending until explicitly generated.
- No seed support is exposed because the existing backend has none. New configuration means
  a new comparison; failed-candidate regeneration preserves its settings and historical ID.
- The local 1.2B model invented target zero and produced redundant/truncated text. Both are
  preserved model limitations. No different model, cloud provider or real human labeling
  study was verified. Server-side cancellation remains unverified.
- Previously deferred manual M4 acceptance checks are not retroactively claimed complete;
  the M1–M4 automated regressions and the specifically described live checks were executed.
- Dataset counts/exports scan local records; this is not a distributed annotation platform.
  There is no dataset import/merge, AI judge, full trajectory comparison or training.
- Corrupt or unsupported record schema versions fail the export as a whole rather than
  being silently skipped; normal valid-record exclusions receive per-reason statistics.

## Exact startup and verification commands

Use the already installed dependency extras. Rebuild local wheels when changing Python
source in the current macOS environment:

```sh
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/python -m build
cd apps/studio
npm ci
npm run build
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python -m build
.venv/bin/python -m pip install --no-deps --force-reinstall ../YourMeow/dist/yourmeow-0.1.0-py3-none-any.whl dist/negocat-0.1.0-py3-none-any.whl
.venv/bin/python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3 --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
```

Open **http://127.0.0.1:8000 → Preferences**. A stopped/missing LM Studio server causes a
visible failure; the application does not start servers or download models. Existing
schema-v1 databases migrate automatically without resetting records.

Independent consumer verification (temporary database, synthetic labels only):

```sh
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python examples/verify_preferences.py --mock
.venv/bin/python examples/verify_preferences.py --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
```

The mock command was executed successfully. Live browser evidence used the same audited
example in `--studio --session-db /private/tmp/yourmeow-m45-live/sessions.sqlite3 --port 8000`
mode; the separate live CLI command above is provided for rerunning, not claimed as an
additional completed inference run. Programmatic interactive use is documented in
[preferences.md](preferences.md). Stop the active Studio writer before a CLI writer uses
the same database.

## Future boundaries

JudgeCat can reuse examples, candidates, comparison order, native exports and the reserved
AI label provenance fields. A future explicit AI-label service must keep judge model/prompt
version separate from human decisions and retain revisions. No automatic judge exists here.

M5 should connect voice execution to the existing runtime cancellation/events and M4
recording observers. Preference generation remains model-only; voice playback must not speak
unexecuted tool proposals or treat provisional output as certified final response. Future
evaluation/training consumers should filter and adjudicate recorded preferences explicitly.

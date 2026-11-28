# M4.8 PlanCat implementation and verification

Verified locally on 2026-11-27 (some artifact timestamps are UTC 2026-11-28).
No commit, push, tag, release, public deployment, model download, inference-server restart,
persistent inference setting change, or paid inference was performed.

## Outcome

Implemented an optional, reusable upfront PlanCat inside YourMeow, enabled by default for
NegoCat's real runtime/Studio use. The planner and executor use independent models/backends.
The existing native LangGraph model/tools loop, tool validation, limits and conversation
protocol remain in place. There is no phase-completion tool, repeated planner, planner agent
repository, embedding router, training, or new profiling subsystem.

**The integration works; Liquid's planning quality is not reliable.** Native JSON Schema
requests resolved output-shape failures in the small smoke test, but retained irrelevant or
unsupported planning content. This is ready for the requested manual inspection, not a claim
that Adaptive routing improves task quality or latency.

The user's follow-up changed Adaptive failure fallback to **thinking ON**. A valid plan still
controls ON/OFF; explicit user ON/OFF wins; cancellation stops execution instead of falling
back. Unit, integration and Studio tests verify that final policy. Initial smoke artifacts
show the earlier OFF fallback and are explicitly historical, not the current policy.

## Design and public configuration

See [PlanCat design, API and manual commands](plancat.md) for the architecture diagram and
configuration examples. The important boundaries are:

1. `PlanCat.plan` receives ordered structured history, system instructions and tool **schemas**.
2. It performs exactly one model-only request, using the existing backend. There are no
   executable tools at that boundary.
3. `PlanDecision` performs bounded strict schema validation. The optional LM Studio backend
   extension requests native `response_format=json_schema`; other backends retain prompt-plus-validation.
4. The runtime copies executor configuration for the run, applies recommendation/override/fallback,
   and adds one advisory message only to actual executor requests. Plans do not accumulate in
   active model history. User instructions and real tool results take precedence.
5. Existing LangGraph execution runs unchanged model/tools routing under the same overall deadline.
6. Existing runtime events/SessionRecorder retain `Run.planning` according to recording policy.

`PlanningConfig` holds enabled, reasoning_mode (`adaptive`, `on`, `off`), independent model,
and planner deadline. `LangGraphRuntime(planner=..., planning=...)` remains optional.
`with_planning` copies settings. `owns_runtime` explicitly controls runtime/planner cleanup.
NegoCat owns Liquid/Qwen model defaults and the executor allowlist; YourMeow contains no such
model restrictions. Mock/direct model-only compatibility is retained.

## Database, privacy and compatibility

There is no new SQL table or schema reset. The new optional `Run.planning` field fits the
existing JSON run payload; older records default to `None`. Existing M4/M4.5 repository,
migration, preference, export and replay tests pass.

- Full recording retains plans and normalized visible planner output after redaction.
- Metadata recording omits plan content and raw output; status/configuration/metrics remain.
- Recording off does not persist the run. Permitted live structured decisions remain available.
- Raw planner output and private model inputs are excluded from ordinary Studio event transport.
- Planner credentials join recorder/transport redaction secrets and are never browser settings.
- Opening saved traces is read-only. Interrupted planner summaries follow run recovery status.
- Model invocation count/usage aggregates remain executor-only; planner usage is separate.
- Run duration includes planning, executor calls, tools and awaited recording. Browser elapsed
  can additionally include initialization/cleanup; it is not a provider loading-time measurement.

Generic redaction remains best effort. Validating output shape does not validate constraint
provenance or task understanding. No semantic enforcement was added.

## Actual local verification

| Check | Result |
|---|---|
| YourMeow Python 3.13.12 | **231 passed, 1 skipped** |
| YourMeow Python 3.11.15 | **231 passed, 1 skipped** |
| Minimal/base environment | **38 passed, 35 skipped** (optional extras absent) |
| NegoCat `.venv` | **20 passed** |
| NegoCat `.venv-wheel` | **20 passed** |
| Frontend Vitest | **48 passed** |
| Offline Playwright | **10 passed** |
| Focused live PlanCat Playwright | **1 passed** (two real user turns, refresh, historical view) |
| Frontend TypeScript/Vite production build | Passed |
| Ruff lint/format; Prettier | Passed |
| Python sdist + wheel builds, both packages | Passed |
| Local wheel installation into both NegoCat environments | Passed |
| pip dependency checks in framework and consumer environments | No broken requirements |

One offline browser test initially failed because it assumed there was one registered fixture
agent. The fixture now includes a second, generic planner-enabled notebook agent. The assertion
was updated to check both actual registrations; the complete 10-test suite then passed.
Earlier callback tests caught an added undefined third argument; the no-planning callback path
was kept compatible. These were fixed test/interface issues, not live model successes.

Focused tests cover one/zero planner calls, valid simple/complex decisions, multi-round tool
execution, explicit overrides, fallback ON for invalid JSON/schema/truncation/provider errors
and timeout, consecutive and concurrent request isolation, cancelled planning with zero
executor requests, overall deadlines, optional structured-output capability, no domain tool
execution by planning, private/raw output filtering, separate model configs, full/metadata/off
recording, redaction, SQLite reopening, historical read-only inspection and generic reuse.

Verified dependency versions: Pydantic 2.14.4, LiteLLM 1.106.12, LangGraph 1.2.24, FastAPI
0.165.0, aiosqlite 0.22.1. See [version artifact](examples/plancat/versions.json).

### Commands actually used

From YourMeow:

```bash
.venv/bin/python -m pytest -q
.venv311/bin/python -m pytest -q
.venv-base/bin/python -m pytest -q
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m build
.venv/bin/python -m pip check
```

From NegoCat:

```bash
.venv/bin/python -m pytest -q
.venv-wheel/bin/python -m pytest -q
.venv/bin/python -m build
.venv/bin/python -m pip check
.venv-wheel/bin/python -m pip check
```

From YourMeow/apps/studio:

```bash
npm test -- --reporter=dot
npm run build
npm run format:check
npm run test:e2e
STUDIO_LIVE=1 STUDIO_LIVE_URL=http://127.0.0.1:8028 npm run test:e2e -- --grep PlanCat
```

The smoke server was started with NegoCat's `.venv/bin/python examples/studio.py
--session-db /private/tmp/yourmeow-m48-plancat-verification-20261127.sqlite3 --port 8028`.
Only that owned Studio process was restarted; LM Studio was left running. The user's actual
`~/.yourmeow/sessions.sqlite3` was not used. The verification database is retained separately.

Both local wheels were rebuilt/reinstalled because this macOS environment uses wheel installs
instead of editable `.pth` loading. Neutral-directory imports resolve to NegoCat's actual
site-packages installation, not a `sys.path` workaround.

## Actual live observations

LM Studio exposed installed Liquid MLX 8-bit and Qwen MLX 4-bit models. Qwen had an 8192-token
loaded context. Normal JIT loading/switching was allowed by the prior user authorization; no
residency settings were changed. This was a smoke test, not a controlled warm/cold benchmark.

### Initial prompt-only output failures

The first Studio smoke completed both executor turns, but both planner outputs failed schema
validation and used the **then-current historical OFF fallback**:

| Input | Planner latency | Recorded total run duration | Executor calls / tools | Planner status |
|---|---:|---:|---:|---|
| `Hello.` | 7.970 s | 31.771 s | 1 / 0 | invalid_planner_output |
| Explicit 90 → 65 savings calculation | 2.654 s | 10.476 s | 2 / 1 | invalid_planner_output |

See [initial full smoke](examples/plancat/initial-prompt-validation-smoke.json). Raw planner
text was not captured in those first two records; this diagnostic gap was corrected by adding
full-policy-only normalized output retention. Do not infer those exact missing texts from later
responses.

An explicit additional model-only diagnostic returned a missing `complexity`, a prose `thinking`
value, nested checklist arrays and an extra closing brace. A single generic prompt clarification
still produced prose instead of the thinking enum and invented constraints. Both outputs are
preserved in [diagnostic](examples/plancat/invalid-output-diagnostic.json) and
[prompt-v2 follow-up](examples/plancat/prompt-v2-smoke.json). These were explicit investigative
requests, not application retry-until-success behavior.

[LM Studio's official documentation](https://github.com/lmstudio-ai/docs/blob/main/1_developer/3_openai-compat/structured-output.md)
describes native JSON Schema output for GGUF and MLX. The backend was extended to send that
parameter at the model-only boundary, and Pydantic validation remains mandatory. The
[schema-requested follow-up](examples/plancat/schema-enforced-smoke.json) returned schema-valid
content but still made irrelevant bill assumptions. Structural success was not reported as
semantic correctness.

### Schema-requested Studio smoke

| Input | Planning status / recommendation | Planner latency | Recorded total run duration | Executor calls / tools |
|---|---|---:|---:|---:|
| `Hello.` | completed / OFF | 1.994 s | 26.767 s | 1 / 0 |
| Explicit 90 → 65 savings calculation | completed / OFF | 1.981 s | 7.401 s | 2 / 1 |

Run IDs:
- Greeting: `44ead158-650f-4f25-9a6f-5600e9ea4b7f`.
- Calculation: `09b59e64-81b9-4b1c-af36-66371e20c727`.

The greeting plan wrongly included `Confirm current bill amount` and `Clarify target bill or
budget limit`. The calculation plan wrongly listed `current_bill` and `target_bill` as missing,
even though both were supplied, and fabricated output-style constraints. Qwen still made the
correct `calculate_savings` request and used its real result. Its greeting became unnecessarily
bill-focused; this is a visible advisory-quality limitation.

Actual tool call ID: `391676935`. Actual result:

```json
{"monthly_savings": 25, "annual_savings": 300}
```

A deterministic inspection of recorded data verified that this exact correlated tool result
appeared in executor invocation #2's ordered input. Final response:

> By reducing your monthly bill from $90 to $65, you would save $25 per month, which totals $300 in annual savings.

Each run has one `planner_started` and one `planner_completed` event. See
[full retained smoke](examples/plancat/live-smoke.json) and
[tool-flow evidence](examples/plancat/tool-flow-evidence.json).
The browser test refreshed, reopened the recorded conversation and displayed historical planning
without adding new runs. It exercised all five settings selections without extra inference.
ON/OFF override application, cancellation and failure fallback were verified deterministically;
there was no broad live reasoning-quality campaign.

The final source makes one additional domain-neutral wording cleanup (replacing a bill/budget
reference in the generic greeting instruction with “missing task parameters”) and adds transport
secret-redaction coverage. These final edits passed deterministic tests; the retained live
artifacts correspond to the immediately preceding prompt fingerprint, not a newly repeated
quality experiment. Historical evidence has not been rewritten.

## Actual UI screenshots

Screenshots are local artifacts under the already-ignored `docs/screenshots/` directory:

- [Live settings](screenshots/m48-live-settings.png).
- [Live greeting plan](screenshots/m48-live-trace.png).
- [Live calculation and planning trace](screenshots/m48-live-tool-trace.png).
- [Historical dark trace after refresh](screenshots/m48-live-historical-dark.png).
- [Smaller viewport](screenshots/m48-live-mobile.png).

Initial failed-planner screenshots remain under `m48-initial-live-*`; scripted offline screenshots
are labeled `m48-offline-*`. Tracked earlier milestone screenshots were restored to their
pre-test bytes after browser regression runs.

## Files for this milestone

YourMeow additions:

- `yourmeow/planning/{__init__,models,planner}.py`.
- `tests/test_planning.py`, `tests/test_planning_studio.py`.
- `apps/studio/e2e/plancat.spec.ts`.
- `docs/plancat.md`, this report and `docs/examples/plancat/*`.

YourMeow modifications for M4.8:

- `core/agent.py`: optional runtime ownership/cleanup.
- `backends/litellm.py`: optional provider-aware structured model-only response.
- `runtime/{graph,models}.py`: optional preflight, events, request-scoped reasoning/advisory.
- `sessions/{models,recorder,service,memory,sqlite}.py`: retained policy-filtered planning,
  actual executor config, planner secret redaction, interrupted summary recovery.
- `studio/{protocol,registry,server,models}.py`: independent planning settings, transport,
  credential isolation and role-specific model discovery.
- `apps/studio/src/{App,useStudio,types}.tsx/ts`, `components/{Settings,Trace,invocations}`,
  associated component tests, `styles.css`: controls, transport, historical plan display.
- `tests/fixtures/studio_host.py`, `e2e/offline.spec.ts`: generic second-agent fixture and assertions.
- README, architecture and engineering lessons: configuration, limitations and future research.

NegoCat modifications for M4.8:

- `negocat/agent.py`: consumer planner defaults/injection and ownership; executor remains Qwen.
- `examples/{studio,chat,sessions}.py`: enabled/Adaptive runtime defaults and explicit controls.
- `tests/test_agent.py`: default independence and injected override verification.
- README: startup, five configurations and links.

The working trees already contained substantial earlier uncommitted improvements. They remain
uncommitted and were not reset. Full status snapshots are in
[YourMeow status](examples/plancat/git-status-yourmeow.txt) and
[NegoCat status](examples/plancat/git-status-negocat.txt). Historical adaptive-reasoning/replay
artifacts and the external phased-runtime archive were preserved. No staged changes were created.

## Known limitations and next manual checks

- Liquid's schema-valid plans can be irrelevant, fabricate constraints and identify known facts
  as missing. No semantic guardrail is implemented; do not equate completion with a good plan.
- Only the greeting and explicit calculation were tested live through Studio. Complex reasoning
  quality, corrections, ON/OFF trade-offs and alternate planner backends need manual evaluation.
- Valid ON recommendations and failure ON paths are deterministic-test verified, not a new live
  quality/latency comparison. Unsupported executor thinking produces a clear failed run.
- The planner uses retained history without automatic truncation; provider context overflow fails
  and is recorded. Long contexts and model switching can add substantial overhead.
- Server-side inference and already-running synchronous tools may continue after client cancellation;
  existing cancellation boundaries and limitations remain.
- Runtime usage/model-call counters refer to executor calls; planner costs/tokens are separate.
- Native JSON Schema support is currently verified for LM Studio only. Generic backends can use
  prompt validation or explicitly implement the optional capability.
- No inference optimization, automatic replanning, semantic grounding enforcement, trained router,
  embedding routing, fine-tuning or voice implementation was introduced.

Manually test the five configurations and representative prompts in [the launch guide](plancat.md).
Evaluate whether the checklist helps or distracts before enabling any more elaborate reasoning
policy. [Engineering/interview notes](engineering-lessons.md#embedding-based-adaptive-reasoning-routing-future-research)
discuss embedding/classifier routing strictly as future research, including paired-data needs,
complexity versus benefit, generalization and latency trade-offs.

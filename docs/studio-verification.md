# YourMeow Studio — M3.5 implementation report

Implemented locally on 2026-11-25. Nothing was committed, pushed, tagged, published,
registered with a hosting service, or publicly deployed. Existing LM Studio was used;
no inference server was started/stopped and no model was downloaded. Temporary Studio
and Vite preview servers were used for verification and stopped afterward.

## Result

YourMeow owns a reusable FastAPI/WebSocket host and React/TypeScript/Vite interface.
NegoCat registers through an external factory and supplies its description, example
prompts, model settings, runtime and domain tools. The same frontend was also tested
with a generic Notebook agent, without frontend changes.

The final design uses only black, white and neutral grays in both light and dark themes,
including status indicators. Labels/icons distinguish success, failure and interruption.
The layout includes a collapsible sidebar, centered readable conversation, responsive
mobile navigation, compact expandable tool cards, settings dialog and collapsible trace.

Actual screenshots:

- [Light workspace](screenshots/studio-light.png)
- [Actual savings tool and run trace](screenshots/studio-tools-trace.png)
- [Dark monochrome workspace](screenshots/studio-dark.png)
- [Mobile budget validation](screenshots/studio-mobile.png)

## Architecture

```text
NegoCat / another external consumer
    └─ Studio.register_agent(factory, model, metadata)
         ├─ GET /api/health, /api/agents, /api/agents/{id}
         ├─ built frontend (or Vite development proxy)
         └─ WS /ws/chat
              ├─ validated start / send / cancel commands
              ├─ isolated temporary structured histories
              └─ YourMeow.stream → existing AgentRuntime
                                     └─ LangGraph → LiteLLMBackend / MockBackend
                                                  + existing registered ToolExecutor
Browser ← correlated, privacy-filtered RuntimeEvent envelopes
```

Studio is transport/UI, not a second orchestration system. It does not call LLMs or
execute tools outside the existing agent/runtime path. One factory creates a fresh agent
per run, and Studio closes that agent using existing backend ownership rules. Successful
RunResult history retains complete assistant/tool protocol messages; no rendered text is
used to reconstruct model context. One automatic system prompt is removed from stored
history before YourMeow regenerates it on the next turn.

Conversations are owned by one WebSocket connection, limited to 50, and exist only in
memory. Each conversation permits one active run; IDs isolate simultaneous conversations.
Duplicate submissions and stale cancellation IDs are rejected. Terminal frames are sent
after cleanup/history updates, avoiding a race with the next turn. Cancellation/disconnect
propagates into the actual runtime task, closes streams and cleans resources. Cancelled
or failed turns are visible but are not added to subsequent model history.

## Public interfaces and scoped changes

- `yourmeow.studio.Studio` exposes register_agent(), app and localhost-only run().
  Registration accepts a callable `(ModelConfig) -> YourMeow`, public metadata and an
  initial validated model. The factory must provide a runtime.
- The validated protocol supports start_conversation, send_message and cancel_run.
  Typed server envelopes carry existing RuntimeEvent projections, plus creation,
  cancellation, sanitized startup failure and validation-error notifications.
- RuntimeEvent adds optional tool_call and tool_result fields. These provide actual
  arguments/results immediately; tool cards never parse assistant prose to infer state.
- ToolResult moved to core/models.py so runtime contracts stay importable without
  execution dependencies. Existing imports through tools/executor remain compatible.
- Multi-tool event counters now remain monotonic during sequential execution. No graph
  routing, model connector or tool-execution loop was replaced.
- NegoCat's max_contract_months constraint is now optional when checking a budget-only
  offer. Existing callers supplying a contract limit retain their behavior. No provider
  policies, bill amounts or domain code were added to the framework.

Frontend state uses React hooks/useReducer. Tool cards correlate run, model turn and
original call ID, so a provider reusing an ID in later rounds does not merge executions.
Final text is assigned once from final_response; run_completed updates status without
duplicating content. Provisional deltas are not displayed as certified assistant text.
Per-message trace controls select the corresponding run, not merely the latest run.
Usage is summed once per completed model turn; missing fields or incomplete model calls
leave full-run totals unavailable. Null durations are never converted to invented zeros.

## Files added or modified

YourMeow added:

- yourmeow/studio/{__init__,server,registry,protocol}.py
- apps/studio/package.json and package-lock.json
- apps/studio/{index.html,tsconfig.json,vite.config.ts,playwright.config.ts}
- apps/studio/src/{main.tsx,App.tsx,types.ts,state.ts,useStudio.ts,styles.css}
- apps/studio/src/components/{ToolCard,Trace,Settings}.tsx
- apps/studio/src/{test-setup.ts,state.test.ts,App.test.tsx}
- apps/studio/src/components/components.test.tsx
- apps/studio/e2e/{offline,live}.spec.ts
- tests/test_studio.py, tests/fixtures/studio_host.py and test-package markers for module launch
- docs/studio.md, docs/studio-verification.md, docs/screenshots/*.png

YourMeow modified:

- pyproject.toml (optional Studio extra)
- README.md
- yourmeow/core/models.py, runtime/models.py, runtime/graph.py, tools/executor.py
- .github/workflows/ci.yml and .gitignore

NegoCat added examples/studio.py (including an explicit frontend asset directory option) and updated README.md, negocat/tools.py and
tests/test_tools.py. Existing CLI demonstrations remain available.

## Actual verification results

Python environments: persistent repository-local .venv and .venv311.
Verified Python versions: 3.13.12 and 3.11.15.
Verified Python dependencies: FastAPI 0.165.0, Uvicorn 0.54.0, Pydantic 2.14.4,
LangGraph 1.2.24, LiteLLM 1.106.12.

Frontend environment: Node 25.8.0, npm 11.11.0, React 19.3.1, TypeScript 7.0.2,
Vite 8.3.8, Tailwind 4.3.5, Lucide 1.80.0, Vitest 4.1.12, Playwright 1.65.1.
CI is configured for Node 24 LTS; remote GitHub Actions has not been executed.

Executed on both Python versions:

```text
YourMeow: 65 passed, 1 skipped
NegoCat: 7 passed
```

This includes all M1–M3 regression tests. The skip is the existing opt-in provider test.
Studio tests cover registration/duplicates, factory initialization, settings snapshots,
credential exclusion, dropping a secret on endpoint changes, strict origins, malformed
JSON/binary messages, conversation isolation, full protocol history, multiple tool
results, cancellation, duplicate/stale commands, disconnect cleanup, sanitized factory
failure and exclusion of cancelled turns from subsequent history.

Actual frontend output:

```text
Test Files  3 passed (3)
Tests       22 passed (22)
All matched files use Prettier code style!
```

Actual offline browser output:

```text
3 passed
```

These browser tests run the actual frontend against an explicit scripted mock backend,
real LangGraph and real Python tool execution. They cover Markdown/table/code rendering,
multiple collapsible tool cards, conversation context/isolation, stop, failures, theme
switching, settings validation, unsafe HTML rejection, scrolling and mobile navigation.
Unit tests additionally cover stale events, ID reuse across model turns, duplicate
submission prevention, exact final-message rendering, and missing/incomplete metrics.

The production build passed TypeScript strict/no-unused checks and Vite build. The final
bundle was approximately 422 KB JS (130 KB gzip) and 28 KB CSS (7 KB gzip).
Ruff lint and formatting checks, Prettier checks, and both git diff --check commands passed.
Both local Python source/wheel builds passed. Installed-wheel suites produced:

```text
65 passed, 1 skipped
7 passed
No broken requirements found.
```

Base-wheel isolation produced:

```text
Install Studio support: pip install "yourmeow[studio]"
Base imports remain isolated
8 passed, 3 skipped
```

No FastAPI or LangGraph was present in that base environment. The optional Studio import
reported its installation command while ordinary package/mock imports remained usable.

Additional actual browser checks:

```text
REGISTERED MOCK HOST: NegoCat: Hello Studio
VITE PROXY: agents API and WebSocket connected
COPY: actual browser clipboard verified
```

## Actual live LM Studio verification

The existing server at http://127.0.0.1:1234/v1 and loaded liquid/lfm2.5-1.2b model were
used through NegoCat's Studio registration. Playwright controlled installed Google Chrome.
The live suite completed with **2 passed** and no test retries.

| Interaction | Observed result |
| --- | --- |
| $90 bill → $65 target | Actual calculate_savings card completed; output monthly_savings=25 and annual_savings=300; model response followed the result |
| $65 and $75 offers vs $90 | Actual compare_offers card completed; structured results included first-year savings 300 and 180 |
| $75 offer vs $70 budget | Actual validate_offer card completed; valid=false with monthly_bill_exceeds_budget |
| Follow-up about earlier target | Model answered 65 using server-retained protocol context |
| New conversation | UI was empty and isolated; deterministic backend tests also verified no prior messages entered a fresh conversation |
| Stop during generation | Server cancellation notification produced an interrupted UI state; Studio connection remained open |
| Unreachable endpoint | Changing only that run's model endpoint to 127.0.0.1:1 produced an actionable error, no final answer and an enabled composer |

The existing LM Studio process was not disconnected or stopped to simulate an outage;
an unreachable alternate endpoint exercised the real failure path without disturbing it.
Desktop 1440×1000, mobile 390×844, light/dark, tool details and the trace panel were
inspected and captured from the actual application.

A model limitation was observed and preserved in screenshots: after the correct $25/$300
tool result, the 1.2B model added a contradictory "$15 less each month" sentence. It also
sometimes invented a fee-related explanation. Studio neither fabricated the tool result
nor rewrote model text. These tests verify data transport/execution/rendering, not perfect
semantic correctness of every model sentence. Larger-model behavior and cloud/Ollama
Studio execution were not live-verified.

## Security, trade-offs and limitations

- Black/white styling uses neutral labels/icons rather than color-only status semantics.
- FastAPI serves a prebuilt frontend from an editable checkout; Vite is optional for
  development. Wheels contain Python API code, not bundled JS. Pass frontend_dir to
  serve an independently built bundle from a wheel installation.
- Node dependencies and Studio Python dependencies remain optional. No separate Node API,
  desktop shell, Redux, analytics, persistence or second model loop was introduced.
- Keys remain in Python and are excluded from public model settings, repr and event
  results. API keys cannot be submitted by the browser. Only the theme is stored in
  localStorage. Explicit acknowledgement gates non-local provider requests.
- Local binding, narrow CORS/host/origin checks, safe Markdown, disabled embedded remote
  images and production CSP were implemented. This is trusted local development, not a
  public authenticated/multi-tenant deployment.
- Disconnect discards server histories. The UI becomes view-only until reload; automatic
  reconnection/resumption is intentionally absent rather than pretending to preserve state.
- Stop means client/runtime task cancellation and cleanup. Underlying synchronous threads
  may continue, and server-side inference termination was not independently measured.
- Per-run histories and results may contain sensitive tool data by design; there is no
  default transcript or tool-argument logging. Third-party SDK debug settings remain
  application-owned.
- EvaClaw revision 00cba30 was reviewed for chat/settings/sidebar, WebSocket/store and
  desktop bus boundaries. No AGPL source or branding was copied.

## Start and test

See [the full startup and registration guide](studio.md). In this checkout the frontend
has already been built. Start NegoCat's host with:

```sh
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
```

Open http://127.0.0.1:8000. For a clean setup, first install the documented extras and
run npm ci / npm run build in YourMeow/apps/studio. No hosted deployment is required.

Default frontend verification: npm test, npm run format:check, npm run build,
npm run test:e2e. Live browser tests require the registered LM Studio host and explicit
STUDIO_LIVE=1. CI uses only offline fixtures; it does not make provider requests.

M4 should replace the connection-owned conversation map with an explicit session
repository and add opt-in runtime-event recording before the transport privacy filter.
Run/conversation/request IDs already provide correlation. Retention, redaction, replay
and reconnect semantics should be designed there; none were implemented prematurely.


A final startup check reproduced the machine's hidden-.pth editable-import issue. The
current NegoCat environment was switched to the already-tested local YourMeow/NegoCat
wheels using normal pip installation. Imports were verified from outside both checkouts.
The consumer launcher now supplies a normal static asset path (adjacent checkout by
default, overridable with --frontend-dir); this is not a Python import workaround.
Subsequent Python source changes need local rebuild/reinstallation in wheel mode.
The offline browser fixture uses a normal module launch from the source checkout.

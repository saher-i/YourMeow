# M4.8.4 — Constrained tool calling and reliability verification

## Result and scope

Implemented the three tasks sequentially. Native calling remains the default. Structured calling is optional and currently capability-gated to the verified LM Studio provider aliases. No new runtime loop, model, retry policy, cache, database table or schema migration was introduced. Existing staged M4.8.3 work was preserved. Nothing was committed, pushed, published or publicly deployed.

Structural decoding worked for the tested OFF requests. It did **not** solve semantic tool selection or complete the negotiation workflow. Thinking ON produced empty structured outputs in several probes, now rejected as unusable rather than presented as successful answers. Do not adopt structured Adaptive as a verified reliable configuration yet.

## Architecture

```mermaid
flowchart TD
  A[Agent and request-local router/planner] --> B[Existing LangGraph model node]
  B --> C{Configured tool strategy}
  C --> N[Native tool declarations]
  C --> S[Deterministic action schema and system prefix]
  S --> L[LiteLLM response_format JSON Schema]
  N --> P[LM Studio / installed MLX / Qwen]
  L --> P
  P --> V[Completed action validation and normalization]
  V --> T[Existing strict ToolExecutor]
  T --> B
  B --> R[Existing recorder and Studio trace]
```

ToolRegistry definitions generate both tool instructions and per-tool argument branches. Structured requests contain no native tool declarations. The pure adapter reconstructs normal assistant/tool-call messages with assigned IDs; the existing runtime executes them. Tool results become explicit serialized data envelopes on the structured wire, while logical conversation history retains normal protocol messages. No additional selection inference is used.

## Task 1 — non-retryable argument failures

Invalid arguments never execute. A structured validation error includes safe rule/path details and retryable=false. The tool name is removed from available definitions for the remainder of the request. A stubborn repeated request, including another call in the same batch, is rejected as tool_retry_blocked and terminates the loop. Other available tools and conversational clarification remain possible. Restrictions reset on the next user request; successful repeated calls remain allowed. No argument coercion was added.

See [Task 1 evidence](m484-task1.md).

## Task 2 — actual local model evidence

Existing Qwen3.5-9B MLX4bit, context8192, temperature0; no server changes. These are individual observations, not a controlled population speedup estimate. Independent requests can generate different outputs. Executor model counts exclude separate Adaptive router inference; wall time includes request orchestration.

| Generic probe | Runtime result | Executor calls | Executed tools | Wall seconds |
|---|---|---:|---:|---:|
| Native OFF nullable/type probe | Completed, tool validation failed | 2 | 0 | 24.022 |
| Structured OFF same request | Completed, correct typed arguments | 2 | 1 | 7.316 |
| Native ON same request | Completed, tool validation failed | 2 | 0 | 20.188 |
| Structured ON same request | Failed, empty structured action | 1 | 0 | 2.717 |
| Structured OFF dependent streaming calculations | Completed, result14 | 3 | 3 | 6.729 |
| Structured OFF history first turn | Completed | 1 | 0 | 1.917 |
| Structured OFF history follow-up | Completed, retained maple reference | 1 | 0 | 1.318 |

The typed tool received string alpha, integer2, number65.5, JSON null, array[65,75], enum known, with optional note omitted. Native nullable requests instead supplied an invalid string. The structured dependent probe executed two independent calls, then a dependent call using their actual results. All returned action trees were validated before any execution.

Additional live edges: thinking-ON greeting failed with empty output in25.904s; an8-token budget failed output_budget_exhausted in0.922s; cancellation closed the opened provider stream in0.146s with zero tool executions. Closing the stream does not prove server-side inference stopped.

### Original five-turn Negotiator scenario

| Strategy | Per-turn wall seconds | Actual outcome |
|---|---|---|
| Native Adaptive | 7.959,2.526,58.868,19.183,33.503 | Three invalid tool requests across turns; one fee-violating offer recorded; no approval summary |
| Structured Adaptive | 13.639,6.264,2.638,2.156,2.210 | Calculator on turn2; turns3–5 empty structured failures; zero offers recorded |
| Structured Always OFF | 4.465,6.264,10.977,8.591,8.246 | All selected tool arguments valid; zero offers recorded; no approval summary |

Structured Adaptive incorrectly stated30/month savings for a75 offer against90 (correct15). Structured OFF calculated the final62 offer's336 annual savings but continued bargaining instead of requesting customer approval. Native output invented loyalty history. These failures were retained. The diagnostic continue-after-failure option sent later representative turns once; it did not retry a failed input. Failed turns remained excluded from active model context.

Raw normalized responses, exact outbound JSON, tool results, token usage, timings, router decisions and private state are retained under [artifacts](examples/constrained-tools/). Early generic structured-ON artifacts used finish_reason=invalid_action; final code preserves provider finish reason and records structured_error separately. The later live edge export exercises that corrected provenance.

### Recording, streaming and compatibility

Full recording retains prepared model messages, action schema and raw structured completion subject to redaction. Metadata/off do not gain private input capture. Public runtime transport excludes private schemas/inputs. Streaming buffers JSON until completion and validation; incomplete actions never execute. Backend first-token timing remains distinct from first validated visible text. Old records default missing fields correctly.

Preference candidates from recorded structured invocations reuse the exact saved request/schema with model-only generation. They never execute tools. Native export retains schema provenance; text-only DPO export explicitly excludes incompatible structured-protocol examples. No historical preference context was rewritten.

Local JSON pointers are relocated; literal JSON values are preserved. Remote/dynamic/anchor references are rejected. Advanced recursive/conditional/pattern schemas are not live-certified. Native strict=true is not claimed to enforce argument types. See [configuration and supported boundary](constrained-tool-calling.md), [Task 2](m484-task2.md).

## Task 3 — cache investigation

Automatic prefix KV reuse was observed with explicit installed engine log counters. Structured repeated prefixes reported3840 cached tokens; leading-prefix controls reported0. Client TTFT was4.853s first versus0.449s repeated, and4.740s on the changed-prefix control. Native repeated prefixes also reported3840 cached tokens; its changed-prefix control retained256 host/template tokens. This distinguishes cache evidence from model warmup or merely faster responses.

Prefill duration, API cached-token fields and isolated grammar compilation time were unavailable. The installed integration caches tokenizer vocabulary, creates a schema compiler per request and a fresh matcher state. No explicit schema-to-compiled-grammar cache was found at that boundary; possible library-internal reuse is unknown. Six fixed-input grammar probes do not establish compilation reuse. No custom KV or response cache was implemented. See [full measured table and source references](m484-task3.md).

## Verification actually executed

| Check | Result |
|---|---|
| YourMeow Python3.13 | 328 passed,1 skipped |
| YourMeow Python3.11 | 328 passed,1 skipped |
| Base optional-dependency environment | 38 passed,41 skipped |
| NegoCat installed-wheel environment | 42 passed |
| NegoCat second wheel environment | 42 passed |
| Frontend unit tests | 58 passed |
| Offline Playwright browser tests | 15 passed |
| Frontend production build | Passed |
| Ruff lint/format | Passed after formatting documentation example |
| Prettier | Passed |
| Both local Python wheel/sdist builds | Passed |
| pip check | Passed in all five environments |
| Consumer import verification | Installed site-packages; every package Python file matched source |

The deterministic tests cover per-request blocked tools, successful repeats, schema branches and types, exact recorded contexts, privacy, multiple/dependent calls, cancellation/timeouts, malformed/truncated outputs, concurrent isolation, profiling and optional router/planner compatibility. Browser tests cover strategy settings, actual fixture tools, restored schemas and switching back to native with context. These browser tests use an explicit mock backend; they do not prove engine decoding constraints. Live verification above supplies separate real-engine evidence. No new live UI screenshot was captured for this milestone; do not confuse earlier screenshots with this verification.

## Manual launch and reproduction

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3 --tool-calling structured --thinking off
```

Open the localhost URL printed by Studio. The tool strategy is also selectable in existing model settings and applies to subsequent runs without replacing conversation history. Native remains the default; omit the thinking override for Adaptive, subject to the observed ON limitation. Explicit OFF bypasses router inference according to the existing override policy; Arch-Router and optional PlanCat remain available.

From YourMeow, live diagnostic reproduction (each makes local inference requests; use dedicated output directories):

```bash
.venv/bin/python -m examples.verify_constrained_tools --model qwen/qwen3.5-9b --output /private/tmp/m484-generic-new
.venv/bin/python -m examples.verify_structured_edges --model qwen/qwen3.5-9b --output /private/tmp/m484-edges-new
.venv/bin/python -m examples.probe_prompt_cache --model qwen/qwen3.5-9b --output /private/tmp/m484-cache-new
.venv/bin/python -m pytest -q
.venv311/bin/python -m pytest -q
cd apps/studio
npm test -- --run
npm run build
npx playwright test
```

Existing artifacts were not overwritten. Diagnostic databases are temporary, separate from the user's sessions. Recording policy does not configure provider KV-cache lifetime, and deleting application records does not purge provider caches or exported copies.

## Remaining issues and recommendation

Use native as the compatibility default, or explicitly test structured OFF for type safety. Investigate empty structured thinking-ON completions separately; no automatic retry/token escalation was added. Tool selection, offer tracking, approval transitions and mathematical explanations still need semantic evaluation. Grammar guarantees shape, not grounded intent. Engine automatic prefix caching already benefits deterministic static instructions/schema ordering; no cache implementation is justified here. No20-conversation campaign or inference optimization was started.

## Files changed for this milestone

The following inventory is the incremental working-tree delta relative to the existing staged baseline, plus new untracked files. Prior staged M4.8.3 files remain preserved.

### YourMeow

- `README.md`
- `apps/studio/e2e/structured.spec.ts`
- `apps/studio/src/App.tsx`
- `apps/studio/src/components/Settings.test.tsx`
- `apps/studio/src/components/Settings.tsx`
- `apps/studio/src/components/ToolCard.tsx`
- `apps/studio/src/components/Trace.tsx`
- `apps/studio/src/components/components.test.tsx`
- `apps/studio/src/components/invocations.ts`
- `apps/studio/src/state.ts`
- `apps/studio/src/types.ts`
- `apps/studio/src/useStudio.ts`
- `docs/architecture.md`
- `docs/constrained-tool-calling.md`
- `docs/engineering-lessons.md`
- `docs/examples/constrained-tools/cache-v1/engine-source-evidence.json`
- `docs/examples/constrained-tools/cache-v1/manifest.json`
- `docs/examples/constrained-tools/cache-v1/results.json`
- `docs/examples/constrained-tools/environment.json`
- `docs/examples/constrained-tools/live-edges-v1/cancel-off-session.json`
- `docs/examples/constrained-tools/live-edges-v1/greeting-on-session.json`
- `docs/examples/constrained-tools/live-edges-v1/manifest.json`
- `docs/examples/constrained-tools/live-edges-v1/results.json`
- `docs/examples/constrained-tools/live-edges-v1/truncated-off-session.json`
- `docs/examples/constrained-tools/live-generic-v1/dependent-stream-session.json`
- `docs/examples/constrained-tools/live-generic-v1/history-session.json`
- `docs/examples/constrained-tools/live-generic-v1/manifest.json`
- `docs/examples/constrained-tools/live-generic-v1/requests.json`
- `docs/examples/constrained-tools/live-generic-v1/results.json`
- `docs/examples/constrained-tools/live-generic-v1/types-native-off-session.json`
- `docs/examples/constrained-tools/live-generic-v1/types-native-on-session.json`
- `docs/examples/constrained-tools/live-generic-v1/types-structured-off-session.json`
- `docs/examples/constrained-tools/live-generic-v1/types-structured-on-session.json`
- `docs/examples/constrained-tools/live-negotiator-native-adaptive-v1/fixture.json`
- `docs/examples/constrained-tools/live-negotiator-native-adaptive-v1/manifest.json`
- `docs/examples/constrained-tools/live-negotiator-native-adaptive-v1/requests.json`
- `docs/examples/constrained-tools/live-negotiator-native-adaptive-v1/session.json`
- `docs/examples/constrained-tools/live-negotiator-native-adaptive-v1/turns.json`
- `docs/examples/constrained-tools/live-negotiator-structured-adaptive-v1/fixture.json`
- `docs/examples/constrained-tools/live-negotiator-structured-adaptive-v1/manifest.json`
- `docs/examples/constrained-tools/live-negotiator-structured-adaptive-v1/requests.json`
- `docs/examples/constrained-tools/live-negotiator-structured-adaptive-v1/session.json`
- `docs/examples/constrained-tools/live-negotiator-structured-adaptive-v1/turns.json`
- `docs/examples/constrained-tools/live-negotiator-structured-off-v1/fixture.json`
- `docs/examples/constrained-tools/live-negotiator-structured-off-v1/manifest.json`
- `docs/examples/constrained-tools/live-negotiator-structured-off-v1/requests.json`
- `docs/examples/constrained-tools/live-negotiator-structured-off-v1/session.json`
- `docs/examples/constrained-tools/live-negotiator-structured-off-v1/turns.json`
- `docs/m484-task1.md`
- `docs/m484-task2.md`
- `docs/m484-task3.md`
- `examples/probe_prompt_cache.py`
- `examples/verify_constrained_tools.py`
- `examples/verify_structured_edges.py`
- `tests/fixtures/studio_host.py`
- `tests/test_nonretryable_tools.py`
- `tests/test_structured_tools.py`
- `yourmeow/backends/litellm.py`
- `yourmeow/core/config.py`
- `yourmeow/core/models.py`
- `yourmeow/inference/profiler.py`
- `yourmeow/llm/structured.py`
- `yourmeow/preferences/export.py`
- `yourmeow/preferences/generator.py`
- `yourmeow/preferences/models.py`
- `yourmeow/preferences/service.py`
- `yourmeow/runtime/graph.py`
- `yourmeow/runtime/models.py`
- `yourmeow/sessions/models.py`
- `yourmeow/sessions/recorder.py`
- `yourmeow/studio/protocol.py`
- `yourmeow/studio/server.py`
- `yourmeow/studio/sessions.py`
- `yourmeow/tools/executor.py`

Current Git status (existing staged work included):

```text
MM README.md
A  apps/studio/e2e/interaction.spec.ts
M  apps/studio/e2e/offline.spec.ts
MM apps/studio/src/App.tsx
A  apps/studio/src/components/InteractionPanel.test.tsx
A  apps/studio/src/components/InteractionPanel.tsx
 M apps/studio/src/components/Settings.test.tsx
 M apps/studio/src/components/Settings.tsx
 M apps/studio/src/components/ToolCard.tsx
 M apps/studio/src/components/Trace.tsx
 M apps/studio/src/components/components.test.tsx
 M apps/studio/src/components/invocations.ts
MM apps/studio/src/state.ts
M  apps/studio/src/styles.css
MM apps/studio/src/types.ts
MM apps/studio/src/useStudio.ts
MM docs/architecture.md
MM docs/engineering-lessons.md
A  docs/examples/negotiator/live-v1-continuation/fixture.json
A  docs/examples/negotiator/live-v1-continuation/manifest.json
A  docs/examples/negotiator/live-v1-continuation/requests.json
A  docs/examples/negotiator/live-v1-continuation/session.json
A  docs/examples/negotiator/live-v1-continuation/turns.json
A  docs/examples/negotiator/live-v1/fixture.json
A  docs/examples/negotiator/live-v1/manifest.json
A  docs/examples/negotiator/live-v1/requests.json
A  docs/examples/negotiator/live-v1/session.json
A  docs/examples/negotiator/live-v1/turns.json
A  docs/examples/negotiator/summary.json
A  docs/examples/negotiator/verification-outputs.txt
A  docs/m483-verification.md
A  docs/negotiator-mode.md
MM tests/fixtures/studio_host.py
A  tests/test_interaction.py
 M yourmeow/backends/litellm.py
M  yourmeow/core/agent.py
 M yourmeow/core/config.py
 M yourmeow/core/models.py
 M yourmeow/inference/profiler.py
 M yourmeow/preferences/export.py
 M yourmeow/preferences/generator.py
 M yourmeow/preferences/models.py
 M yourmeow/preferences/service.py
 M yourmeow/runtime/graph.py
 M yourmeow/runtime/models.py
 M yourmeow/sessions/models.py
 M yourmeow/sessions/recorder.py
M  yourmeow/sessions/service.py
A  yourmeow/studio/interaction.py
MM yourmeow/studio/protocol.py
M  yourmeow/studio/registry.py
MM yourmeow/studio/server.py
MM yourmeow/studio/sessions.py
 M yourmeow/tools/executor.py
?? apps/studio/e2e/structured.spec.ts
?? docs/constrained-tool-calling.md
?? docs/examples/constrained-tools/
?? docs/m484-task1.md
?? docs/m484-task2.md
?? docs/m484-task3.md
?? examples/probe_prompt_cache.py
?? examples/verify_constrained_tools.py
?? examples/verify_structured_edges.py
?? tests/test_nonretryable_tools.py
?? tests/test_structured_tools.py
?? yourmeow/llm/structured.py
```

### NegoCat

- `README.md`
- `examples/studio.py`
- `examples/verify_negotiation.py`

Current Git status (existing staged work included):

```text
MM README.md
A  examples/fixtures/negotiation.json
MM examples/studio.py
AM examples/verify_negotiation.py
M  negocat/agent.py
A  negocat/interaction.py
A  negocat/negotiation.py
M  negocat/prompts.py
A  tests/test_negotiation.py
A  tests/test_negotiation_studio.py
```


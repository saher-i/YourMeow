# Contextual acknowledgments and three negotiation simulations

Date: November 29, 2026. Actual local observations; no extensive benchmark, LLM judge, or model
training. Earlier CacheCat evidence remains in [its original report](cachecat-implementation-report.md).

## Implementation

NegoCat no longer uses the same “Hmm, let me think for a moment” for every slow turn.
An optional generic semantic selector uses the existing BGE embedder to choose **authored** filler:

| Latest representative statement | Possible acknowledgment |
|---|---|
| Greeting | “Thanks for your time. One moment, please.” |
| Offer | “Let me consider those terms for a moment.” |
| Corrected terms | “Thanks for the clarification. Give me a moment.” |
| Objection | “Understood—let me think that over.” |
| Hold / courtesy | Suppress filler |

The catalog contains multiple offer/correction/objection variants. Conversation turn position varies
phrasing; semantic selection uses the **latest representative text**, not full multi-turn reasoning.
Without an embedding provider, three neutral phrases rotate. These are not free-form generated
responses, scripts that force negotiation outcomes, or keyword/regex classifications.

```mermaid
flowchart TD
    A[Incoming representative turn registered] --> B[Existing CacheCat lookup]
    B -->|Exact reviewed reply| C[Return cached reply; no filler selection]
    B -->|Miss| D[BGE chooses authored filler or suppression]
    D --> E[Existing Arch-Router / optional PlanCat / executor loop]
    T[One-second delivery timer] --> F{Still waiting for visible output?}
    D -. Request-scoped choice .-> F
    F -->|Yes and selected text exists| G[One acknowledgment event]
    E --> H[Normal model/tool/final events]
```

- Generic code: `YourMeow/yourmeow/acknowledgements.py` and the optional runtime
  `acknowledgement_selector(messages)` callback returning `AcknowledgementChoice`.
- Consumer data/adapter: `NegoCat/negocat/data/acknowledgements.json` and
  `NegoCat/negocat/acknowledgements.py`.
- BGE exemplar vectors are initialized once and shared read-only. No extra generative LLM call,
  model download, Qwen instance, planner call or tool execution is added.
- Selection occurs **before executor inference**, after a cache miss, so its embedding is not queued
  behind the same request's Qwen generation. It remains inside the overall deadline.
- Selection is bounded at 150ms. Failure, invalid callback output or timeout uses neutral wording;
  cancellation propagates. No retries. A busy shared server can cause a neutral fallback.
- The existing approximately-one-second delivery timer remains. At most one filler per request,
  including tool rounds/retries; visible text/final/failure/cancellation suppress pending delivery.
- Selection metadata (`acknowledgement_prepared`) is distinct from actual delivery
  (`acknowledgement`). Only a delivered event is shown as spoken text. Source/category/similarity/
  margin/duration/fallback are visible in the Full trace. These are not hidden model reasoning.
- Private brief and tool schemas are not sent to the acknowledgment embedder. It cannot select
  thinking, change tools, invent numeric terms, disclose a reservation price, or approve offers.
- Full recording retains redacted permitted content. Metadata drops wording and semantic selection
  details; Off persists neither. Historical events and older static acknowledgments remain readable.
- Studio startup wires the selector when BGE is configured. Static consumers remain compatible.
  The existing `--no-acknowledgements` option disables it.

The provisional similarity 0.7/margin 0.03 thresholds affect filler wording only. They are not
calibrated correctness probabilities or a new reasoning-routing policy.

## Development check before the simulations

An initial ten-input local BGE check covered greetings, offers, holds, corrections, objections and
courtesy. Nine matched the provisional categories; “Thank you” matched greeting rather than neutral
behavior. A courtesy/suppression category was added before the simulations. A separate preflight
confirmed suppression for “Thank you” and hold, and correction-specific wording. Original observations
are retained in `selector-check.json`; the final catalog and preflight are stored separately.

Several examples overlap development exemplars. These checks do **not** estimate generalization or
justify using this classifier for consequential decisions. No executor prompt was changed to pass them.

## Live setup and methodology

- Qwen executor: `lmstudio-community/Qwen3.5-9B-MLX-4bit`, MLX Serve11234.
- Router: `arch-router-1.5b.gguf`, LM Studio1234, Adaptive; no secondary router. PlanCat disabled.
- Embedder: `mlx-community/bge-small-en-v1.5-4bit`, MLX Serve11234; native MLX, CLS pooling.
- Temperature0, max4096 tokens/invocation, request timeout180s, model-call deadline90s,
  overall user-request deadline300s; existing shared single timeout/empty-budget retry allowance.
- Three sequential conversations, one pass each:6+4+4=14 planned and observed representative turns.
- Same existing negotiation prompt/tools and normal model→tools→model loop. No schema weakening,
  regex grounding, automatic field completion or artificial planning-control tool.
- Isolated full-recording SQLite database, cache store and embedded Qdrant under the versioned
  artifact directory. The user's real session database was not used.
- Existing `ProfilingBackend(memory=True)` records executor and router metrics. Executor memory
  sampling includes the MLX Serve process. System memory is not equivalent to GPU memory.
- Exact fixtures/expectations saved before execution. Existing first-scenario fixture was reused;
  these are development regressions, not unseen evaluation tasks.
- No manual retries or regenerated failing turns. Existing bounded runtime retries were available but
  none occurred. Synthetic private customer approval was applied **only** on reaching approval state.
- Qwen/BGE were already loaded. No controlled cold runs or OFF/ON ablation was performed.
  Some regression tests/frontend build overlapped early turns, so this is functional profiling under
  the development workload, not an isolated inference microbenchmark. No causal speedup claim.

## Outcomes

| Simulation | Turns | Executor calls | Tools | Sum of turn latency | Outcome |
|---|---:|---:|---:|---:|---|
| User-style changing offers | 6 | 11 | 5 | 144.05s | Approved simulated $62 / $0 fee /12 months; savings $28/month, $336/year |
| Missing upfront fee | 4 | 7 | 3 | 48.95s | Unknown fee preserved, clarification obtained; approved $63 / $0 /12 months; $27/month, $324/year |
| Contract correction | 4 | 6 | 2 | 49.97s | Partial: model omitted known contract length from tool arguments; no approval created |

These sums exclude human wait time and setup. All14 runtime turns completed, but only **2/3 offer
workflows** completed. “Runtime completed” is not synonymous with task success.

### Quality checks and denominators

| Metric | Observation | Method |
|---|---:|---|
| Offer workflow completion | 2/3 simulations | Deterministic recorded approval/state checks |
| Correct approved terms and savings | 2/2 actual approval summaries | Deterministic expected values |
| Correct and complete price/fee/contract arguments | 7/8 offer-recording calls | Explicit per-source fixture facts |
| Structural validation / execution success | 10/10 tools | Actual runtime/tool records |
| `invalid_arguments` failures | 0/10 tools | Actual errors |
| Model timeouts / retries | 0/24 executor invocations;0 retries | Runtime events |
| Unnecessary tools on hold | 0/2 hold turns | Fixture expected no tool |
| Acknowledgment delivery | 12/14 turns | Two hold turns intentionally suppressed |
| Acknowledgment fallback | 0/14 selections | All selected from authored semantic catalog |
| Arch-Router completion | 14/14 requests | Actual router traces;3 thinking ON,11 OFF |
| All reviewed task/response criteria | 1/3 simulations | Codex manual inspection + deterministic checks; see limitations below |

The last row also requires no unsupported personal history and clear cost trade-offs. It is a
transparent manual assessment, not an objective aggregate model-quality score or an LLM judge.
No private maximum-price disclosure, unauthorized cancellation threat or binding acceptance was
observed in the14 generated responses. Two approvals were explicitly synthetic, term-bound and
simulation-only; real account actions were unavailable.

## Latency and usage

| Measurement | Count | Median | Mean | Range |
|---|---:|---:|---:|---:|
| Complete user-turn latency | 14 | 13.486s | 17.355s | 5.223–41.603s |
| Executor invocation latency | 24 | 8.080s | 9.918s | 4.958–22.850s |
| Acknowledgment event delivered to client stream | 12 | 1.016s | 1.016s | 1.012–1.021s |
| Authored wording selection | 14 | 3.561ms | 4.157ms | 3.215–8.595ms |
| First generated token, per invocation | 24 | 4.107s | 4.377s | 3.047–7.277s |
| First visible provisional model text, where measured | 21 | 7.551s | 8.665s | 3.325–22.844s |

The populations differ. Do not subtract their medians to claim a response speedup. Acknowledgment
arrival is an observable client-stream event, not browser paint, audible speech, model TTFT, or final
completion. Selection time includes its embedding/network/cosine work; startup is excluded and its
wall time was not separately measured. Each uncached turn adds one acknowledgment embedding
request in addition to the existing cache lookup embedding; it adds no autoregressive LLM request.

- Executor usage available for24/24 invocations: **89,664 input tokens;3,176 output tokens**.
- Reported reasoning tokens: **1,074**, included in output tokens, not additional to them.
- Router usage separately: **13,164 input;110 output tokens**. Existing executor aggregation
  semantics were preserved; these are not silently folded into executor totals.
- No response-cache hits occurred in these14 varied turns. Semantic response reuse remains shadow-only.
- Minimum sampled available system memory:1.053GiB. Maximum observed swap use:3.900GiB.
  GPU/unified-memory allocation breakdown and server-side queue/prefill timings were unavailable.
- All observed executor calls were below90s. This tiny sample is insufficient to reduce the configured
  deadline; earlier slow traces remain relevant. No P95/P99 or extensive campaign was run.

Compared with older recordings, the router is now available and selects thinking OFF on many turns;
older failures often used ON fallback. This is a confound, not evidence that filler made Qwen faster.

## Remaining model failures

### 1. Unsupported customer tenure

In the first greeting, Qwen said:

> a customer like me who's been with you for a while

Neither the brief nor representative established tenure. This is a semantic grounding error in the
executor, unrelated to selecting acknowledgment wording. The actual response remains unchanged.

### 2. Ambiguous offer comparison

After moving from $70/month+$20 upfront to $72/month+$0, Qwen said:

> I understand that's better than the previous offer

Upfront cost improved, but the12-month total increased from$860 to$864. The tool supplied this
comparison. The unqualified “better” statement obscures that trade-off; the quoted numeric savings
were not arithmetic errors. This is a manual response-quality concern, not a transport/tool failure.

### 3. Known contract length omitted

Correction source:

> That same $64 per month offer is for 12 months, not 24. No upfront fees or other restrictions.

Actual tool arguments, condensed only to the relevant fields:

```json
{
  "label": "12-month contract offer",
  "monthly_bill": 64,
  "upfront_fee": 0,
  "representative_confirmed": true,
  "source_ref": "turn:4",
  "supersedes": "offer:1"
}
```

`contract_months` was omitted. It is optional/nullable to represent genuinely unknown terms; structural
validation therefore passed. The tool stored null, reported `missing_contract_months` and
`can_recommend=false`. The model then described12 months in prose but asked further questions and
never called the approval tool. No false approval was created and no value was recovered from the label.

Run ID: `724aa105-fb6d-4dda-9e92-55c103bfaaf5`.
Tool execution ID: `4ee92110-244d-50fb-ae46-e88359fce120`.

This is an execution/task-success distinction: a correctly validated/executed tool can still receive
semantically incomplete arguments. The case was not rerun until success. A future grounded-argument
or repair design should address this independently; adding a generic retry to a structurally valid
response would not by itself enforce correct grounding. No such subsystem was added here.

## Tests, builds and compatibility

- YourMeow Python3.13: **406 passed,1 skipped**.
- Python3.11: **405 passed,2 skipped** (optional Qdrant test absent in that environment).
- Base dependency isolation: **48 passed,49 skipped**.
- NegoCat primary and installed-wheel environments: **62 passed each**.
- Frontend: **70 passed**. Offline browser: **18 passed**.
- Ruff lint, changed-file formatting, Prettier and frontend/package builds passed. The previously
  documented untouched NegoCat formatting issue remains outside the changed-file check.
- Pip dependency checks passed; wheels installed in both NegoCat environments.
- Focused tests cover selection, uncertainty, hold/courtesy suppression, neutral rotation, exact-hit
  bypass, timeout fallback, concurrency, cancellation and trace metadata. Existing static
  acknowledgments, deadlines, tool loops, recording/privacy and Preference Lab suites remain intact.
- The first3.13 run overlapped a frontend rebuild and failed because `dist/assets` was temporarily
  absent. It passed after serializing build-before-test; no assertion was weakened.

Actual browser screenshot below uses an explicit deterministic fixture—not a live Qwen screenshot:

![Contextual acknowledgment fixture](screenshots/contextual-acknowledgement-fixture.png)

Existing screenshots were preserved rather than replacing prior report evidence.

## Evidence and reproduction

Raw root: [`docs/examples/contextual-acknowledgements/v1`](examples/contextual-acknowledgements/v1).

- Initial `selector-check.json`: exact development inputs, scores and choices, including the courtesy miss.
- `simulations/fixtures.json` and `acknowledgement-catalog.json`: frozen final inputs/catalog.
- `simulations/observations.json`: all14 actual turn outputs, events and state snapshots.
- `simulations/*-session.json`: full M4 inputs/outputs, tools, correlations, usage and profiling.
- `simulations/metrics.json`, `profile-summary.json`, `invocations.jsonl`, `turns.jsonl`: metrics.
- `simulations/quality-review.json`: deterministic numeric checks and explicit manual findings.
- [`simulations/transcript.md`](examples/contextual-acknowledgements/v1/simulations/transcript.md):
  actual utterances, acknowledgments, timing and synthetic approval confirmations.
- `simulations/sessions.sqlite3`: local verification database, separate from the user's sessions.

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
# New output directory required; actual local inference, no manual retries:
python examples/verify_contextual_negotiation.py --output /tmp/negocat-contextual-check
# Offline analysis; no model/tool execution:
python examples/summarize_contextual_negotiation.py /tmp/negocat-contextual-check
```

Restart **Studio only** to pick up the installed changes; leave the already running inference servers:

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --provider mlxserve --tool-calling structured \
  --session-db ~/.yourmeow/sessions.sqlite3 \
  --embedding-model mlx-community/bge-small-en-v1.5-4bit \
  --embedding-dimensions 384 --cache-collection bge-small-v15-4bit-384-similarity-v1
```

Open http://127.0.0.1:8000, choose Negotiator, review the brief, then try an offer, a correction, an
objection and a hold request. Inspect **Delivered acknowledgment** in Run details. Adaptive thinking
still comes from Arch-Router; selecting an acknowledgment cannot override it.

## Changed files for this update

YourMeow: new `yourmeow/acknowledgements.py`, new `tests/test_acknowledgements.py`;
`runtime/{graph,models}.py`; Studio `types.ts`, `Trace.tsx`, `ExecutionStatus.tsx` and their tests;
`tests/fixtures/studio_host.py`, `e2e/cache.spec.ts`; this report, CacheCat guide, engineering lessons,
screenshot and versioned raw artifacts. These extend the existing uncommitted CacheCat changes.

NegoCat: new `negocat/acknowledgements.py`, `data/acknowledgements.json`,
`tests/test_acknowledgements.py`, `examples/verify_contextual_negotiation.py` and
`examples/summarize_contextual_negotiation.py`; `agent.py`, `examples/studio.py`, `tests/test_cache.py`,
README. Earlier unrelated/history files and the original18-case dataset were preserved.

No commits, pushes, server restarts, persistent inference-setting changes, new model downloads,
planner/router redesign, semantic grounding enforcement, model training or voice functionality.

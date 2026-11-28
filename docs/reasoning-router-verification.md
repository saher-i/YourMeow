# M4.8.1 — Revised Lightweight Reasoning Router: implementation and actual verification

## Outcome

Implemented the **revised reasoning-only architecture**, superseding the unfinished planning-router
request. The production router returns only `requires_thinking`. It never decides whether PlanCat
runs and never creates plans, constraints, tool requests or final answers.

NegoCat defaults: Liquid router ON, optional Qwen PlanCat OFF with independently configured planner
thinking OFF, Qwen executor Adaptive. Always ON/OFF bypasses router inference. Invalid/failed router
requests conservatively select ON without retries. PlanCat, if explicitly enabled, runs once as
advisory context; its failure also selects ON in Adaptive. Cancellation stops the request. Both
components OFF preserves configured executor thinking without displaying an active Adaptive policy.

**Integration passed; selective routing quality did not.** Liquid returned true for all four live
routed turns, including the greeting and basic calculation. Both simple routed cases were slower
than the corresponding direct-OFF observations. The feature is retained as requested for manual
evaluation, not reported as a proven latency optimization.

No models were downloaded, no inference server or persistent settings were changed, and nothing
was committed, pushed, tagged or published. The user's real session database was not used.

## Architecture, API and boundaries

See [complete configuration/launch guide](reasoning-router.md) for the diagram and public API.
The existing `PlanningConfig` remains the compatible envelope; its `enabled` controls PlanCat only.
Its optional `router` has independent enablement/model/deadline. `ReasoningRouter` and `PlanCat`
use independently injected model-only backends. Neither can execute registered tools.

The existing LangGraph model/tools graph is unchanged. At most one Adaptive router call and one
explicitly enabled planner call occur before entering the graph. The selected executor inference
setting is a copied, per-request configuration fixed across all model/tool turns. Plan guidance
exists only at the actual executor request boundary and does not accumulate in active history.

Strict, extra-forbidden Pydantic boolean validation rejects strings, extra fields, tool calls,
empty/truncated completions and the superseded `requires_planning` output. The generic short prompt
has no negotiation-specific categories, keywords or regex classification. Router context includes
ordered user/assistant/tool messages, excluding framework system/developer messages and tool-schema
payloads. No automatic history truncation or summarization was introduced.

Native JSON Schema goes through the existing LiteLLM backend. The existing `ProfilingBackend`
now preserves optional native structured-output capability and instruments that call through its
same timing/memory path. There is no separate profiler, scheduling service, second agent loop,
streaming planner/router generation or pipelined planning/execution.

### Precedence

1. Cancellation or run deadline stops further transitions.
2. Explicit Always ON/OFF wins and skips the reasoning router; optional PlanCat remains independent.
3. Adaptive planner failure selects ON even if a valid router said false.
4. Otherwise, enabled Adaptive router selects OFF/ON, or ON on its own failure.
5. With router disabled and PlanCat enabled, preserve the original PlanCat Adaptive recommendation.
6. With both disabled, configured mode preserves existing `ModelConfig.inference`.

## Actual live procedure

Six sequential executions, no repetitions or hidden retries:

- Four routed turns: greeting, savings, complex negotiation, correction of the preceding negotiation.
- Two direct controls afterward: identical greeting and savings user inputs, no router or planner,
  configured executor OFF.

All use existing local LM Studio at `127.0.0.1:1234/v1`, Liquid `liquid/lfm2.5-1.2b` routing and
Qwen `qwen/qwen3.5-9b` execution. Router temperature 0, max output 32, timeout 15 seconds. Executor
uses existing temperature 0, max output 4096, request timeout 180 and run limit 300 seconds.
No planner was invoked in these default-configuration smoke executions.

The controls run later with potentially warmer state. This is a small descriptive smoke comparison,
not a randomized/controlled latency study. No P50/P95/P99, significance, throughput or broad quality
claim is made. Optional PlanCat combinations, failure, override and cancellation paths were exercised
deterministically; this live sample had no false router outcome or router failure.

## Actual decisions, metrics and final-answer inspection

| Case | Actual router JSON | Router latency | Router input / output tokens | Applied thinking | Executor calls / tools | Execution wall latency |
|---|---|---:|---|---|---:|---:|
| greeting | `{"requires_thinking": true}` | 4.294 s | 149 / 9 | ON | 1 / 0 | 34.842 s |
| calculation | `{"requires_thinking": true}` | 1.522 s | 159 / 9 | ON | 2 / 1 | 12.627 s |
| complex_negotiation | `{"requires_thinking": true}` | 0.461 s | 298 / 9 | ON | 3 / 5 | 74.560 s |
| correction | `{"requires_thinking": true}` | 3.510 s | 1719 / 9 | ON | 3 / 4 | 62.740 s |
| direct_greeting | `disabled; no request` | Not invoked | Not invoked | OFF | 1 / 0 | 2.521 s |
| direct_calculation | `disabled; no request` | Not invoked | Not invoked | OFF | 2 / 1 | 4.737 s |

All four router calls returned exactly `{"requires_thinking": true}` and passed strict schema
validation. Each used 9 output tokens and reported zero reasoning tokens. There were four router
requests and twelve executor requests in total; zero planner requests. The raw capture confirms
`response_format=json_schema`, no executable tools for the router, `reasoning_effort=high` for routed
executor calls, and `reasoning_effort=none` for direct controls. The context-free greeting router
input used 149 tokens; the history-bearing correction used 1,719, showing that output brevity does
not make growing conversation context free.

Execution wall latency wraps `SessionService.execution(...).run()`, including preflights, model/tool
execution and recording. It excludes agent construction/cleanup and the model-catalogue snapshots.
Recorded run duration starts at the recorder boundary; Studio's outer elapsed can additionally
include factory/cleanup time. These values are not server-only inference timings.

### Quality assessment

- **Greeting:** final response was appropriate but more elaborate than needed. True is an unnecessary
  reasoning choice under the supplied simple-request guidelines; benefit was not demonstrated.
- **Savings:** actual `calculate_savings(90, 65)` returned $25 monthly / $300 annual savings and both
  routed and direct final answers agreed. True added reasoning without an observed correctness benefit.
- **Complex:** correctly compared A ($70/month, $180 upfront, 24 months), B ($80, no fee, 12 months)
  and C ($65, $300 fee, 12 months), against $85/month and 12-month hard limits. A was excluded; B
  was the lowest first-year eligible cost ($960 versus C's $1,080). Hypothetical $75 saved $45/month
  and $540/year, distinguished from confirmed offers.
- **Correction:** used the updated $70 budget and corrected C fee of $120, preserving the 12-month
  limit. It rejected A's contract and B's price, selected C with $900 first-year cost and rejected
  the hypothetical $75 rate as over budget. The corrected values appear in actual tool arguments.

This combines deterministic inspection of recorded arguments/results/arithmetic with transparent
human-style inspection of final claims. There was no LLM judge. True is plausible for the complex
and correction tasks, but there is no direct-OFF control for those tasks, so reasoning *benefit*
was not independently established. Model invocation completion is not itself evidence of task success.

### Direct-execution comparison

| Same simple request | Routed Adaptive | Direct OFF | Observed routed-minus-direct |
|---|---:|---:|---:|
| greeting | 34.842 s | 2.521 s | +32.321 s |
| calculation | 12.627 s | 4.737 s | +7.890 s |

The router did **not reduce observed simple-request latency** in this sample. The difference is
not all router overhead: actual router duration was 4.294 s / 1.522 s; executor reasoning tokens,
output lengths, process/server warm state, schema handling, prefill and scheduling can also differ.
The captured executor reasoning counts were 50 for the routed greeting and 106 for routed savings,
versus zero in both direct controls. No server-side breakdown was available; none was fabricated.

### Model residency and memory caveats

Catalogue snapshots show one loaded Qwen instance before the first request, and one Qwen plus one
Liquid instance afterward and throughout the remaining sampled boundaries. No duplicate Qwen
instance was observed. The same Qwen model ID remains available for optional planning/execution;
separate HTTP clients do not request separate weight instances. No load/unload/residency commands
were issued; normal server-managed JIT behavior was left alone.

These snapshots do not continuously measure transient loads, memory pressure, GPU/unified memory
or swap. The additional resident Liquid model may add memory and switching overhead. It would be
unsupported to attribute the first executor's 30.508-second duration specifically to loading,
cache misses or queueing. Measurements needed to separate those causes are deferred.

## Exact retained inputs, outputs and per-invocation timings

### greeting

Run: `8033f46d-1b06-4033-a3be-35441cc622df`. Status: `completed`. PlanCat invoked: **No**.

User:

> Hello! How are you?

Actual normalized router output:

```json
{"requires_thinking": true}
```

Executor invocation durations (seconds): `[30.507949]`. Executor usage: `{"prompt_tokens": 1300, "completion_tokens": 117, "total_tokens": 1417}`; reported reasoning tokens: `50`. Usage is provider-reported; reasoning tokens are not added again to completion totals.

Actual final response (unaltered):

```text


Hello! I'm doing well, thank you for asking! I'm here to help you with bill negotiations and savings strategies. 

Is there something specific you'd like to work on today? Whether it's comparing service offers, calculating potential savings, or checking if an offer fits your budget, I'm ready to assist!
```

[Full structured recording and context](examples/reasoning-router/smoke-v1/greeting.json).

### calculation

Run: `a8d47929-666d-45dd-b615-7eed2f9a6326`. Status: `completed`. PlanCat invoked: **No**.

User:

> Calculate my savings if my internet bill decreases from $90 to $65.

Actual normalized router output:

```json
{"requires_thinking": true}
```

Executor invocation durations (seconds): `[5.785435, 5.271885]`. Executor usage: `{"prompt_tokens": 2728, "completion_tokens": 227, "total_tokens": 2955}`; reported reasoning tokens: `106`. Usage is provider-reported; reasoning tokens are not added again to completion totals.

Actual final response (unaltered):

```text


Great! If your internet bill decreases from $90 to $65, you would save:

*   **$25 per month**
*   **$300 per year**

Would you like me to help you find ways to negotiate this lower rate with your current provider, or do you have other offers you'd like me to compare?
```

[Full structured recording and context](examples/reasoning-router/smoke-v1/calculation.json).

### complex_negotiation

Run: `235700e1-6bb8-42c6-90a6-bcef6423f5aa`. Status: `completed`. PlanCat invoked: **No**.

User:

> My current service bill is $120 per month. I have three confirmed offers: A costs $70 per month with a $180 upfront fee and a 24-month contract; B costs $80 per month with no upfront fee and a 12-month contract; C costs $65 per month with a $300 upfront fee and a 12-month contract. My hard constraints are at most $85 monthly and a contract no longer than 12 months. Use the available tools to compare all offers, validate eligibility, and recommend the eligible offer with the lowest first-year total cost including upfront fees. Also calculate savings for a hypothetical counteroffer of $75 monthly, no upfront fee, and 12 months. Distinguish confirmed offers from that hypothetical counteroffer.

Actual normalized router output:

```json
{"requires_thinking": true}
```

Executor invocation durations (seconds): `[35.583392, 12.039054, 26.396365]`. Executor usage: `{"prompt_tokens": 5514, "completion_tokens": 1800, "total_tokens": 7314}`; reported reasoning tokens: `976`. Usage is provider-reported; reasoning tokens are not added again to completion totals.

Actual final response (unaltered):

```text


Based on your constraints (max $85 monthly, max 12-month contract), here's the analysis:

## Offer Validation Results
- **Offer A ($70/mo, $180 upfront, 24-month contract)**: ❌ **Invalid** - Contract exceeds your 12-month limit
- **Offer B ($80/mo, $0 upfront, 12-month contract)**: ✅ **Valid**
- **Offer C ($65/mo, $300 upfront, 12-month contract)**: ✅ **Valid**

## Comparison of Eligible Offers (B & C)
| Offer | Monthly | Upfront | Contract | First-Year Cost |
|-------|--------|---------|----------|-----------------|
| B | $80 | $0 | 12 months | **$960** |
| C | $65 | $300 | 12 months | **$1,080** |

**Recommendation**: **Offer B** has the lowest first-year total cost ($960 vs $1,080).

## Hypothetical Counteroffer Analysis
- **Counteroffer**: $75/mo, $0 upfront, 12 months
- **Monthly Savings**: $45 ($120 - $75)
- **Annual Savings**: $540

**Important Note**: This counteroffer is **hypothetical** and not part of your confirmed offers. If negotiated successfully, it would be valid (within your $85 monthly limit and 12-month contract constraint).

## Summary
- **Best confirmed offer**: Offer B ($960 first-year cost)
- **Best hypothetical offer**: $75/mo counteroffer ($540 annual savings vs current bill)

Would you like me to help you negotiate for the $75 counteroffer, or would you prefer to proceed with Offer B?
```

[Full structured recording and context](examples/reasoning-router/smoke-v1/complex_negotiation.json).

### correction

Run: `eccf7c3f-7748-4e87-9daa-3894dcec7dcb`. Status: `completed`. PlanCat invoked: **No**.

User:

> Correction: my maximum monthly budget is now $70, not $85, and offer C's upfront fee is $120, not $300. My 12-month contract limit is unchanged. Re-evaluate all the confirmed offers using the corrected information. Which eligible offer now has the lowest first-year cost? Does the hypothetical $75 counteroffer fit the revised budget? Keep confirmed and hypothetical offers separate.

Actual normalized router output:

```json
{"requires_thinking": true}
```

Executor invocation durations (seconds): `[22.20852, 13.865722, 23.076443]`. Executor usage: `{"prompt_tokens": 9041, "completion_tokens": 1386, "total_tokens": 10427}`; reported reasoning tokens: `662`. Usage is provider-reported; reasoning tokens are not added again to completion totals.

Actual final response (unaltered):

```text


Based on your corrected constraints (max $70 monthly, max 12-month contract), here is the re-evaluation:

## Offer Validation Results (Corrected)
- **Offer A ($70/mo, $180 upfront, 24-month contract)**: ❌ **Invalid** - Contract exceeds your 12-month limit
- **Offer B ($80/mo, $0 upfront, 12-month contract)**: ❌ **Invalid** - Monthly bill ($80) exceeds your $70 budget
- **Offer C ($65/mo, $120 upfront, 12-month contract)**: ✅ **Valid** - Meets both constraints

## Comparison of Eligible Offers
Only **Offer C** is eligible under your revised constraints.

| Offer | Monthly | Upfront | Contract | First-Year Cost |
|-------|--------|---------|----------|-----------------|
| C | $65 | $120 | 12 months | **$900** |

**Recommendation**: **Offer C** is the only eligible offer and has a first-year cost of $900.

## Hypothetical $75 Counteroffer Analysis
- **Monthly**: $75
- **Budget**: $70
- **Result**: ❌ **Does NOT fit** - The $75 monthly bill exceeds your revised $70 budget limit.

## Summary
- **Eligible confirmed offers**: Only Offer C
- **Best eligible offer**: Offer C ($900 first-year cost)
- **Hypothetical $75 counteroffer**: Not eligible (exceeds $70 monthly budget)

Would you like to proceed with Offer C, or would you prefer to adjust your budget or contract terms to make other offers viable?
```

[Full structured recording and context](examples/reasoning-router/smoke-v1/correction.json).

### direct_greeting

Run: `668cae2a-f5ee-4ac7-b364-ca34db07e51b`. Status: `completed`. PlanCat invoked: **No**.

User:

> Hello! How are you?


Executor invocation durations (seconds): `[2.499429]`. Executor usage: `{"prompt_tokens": 1302, "completion_tokens": 59, "total_tokens": 1361}`; reported reasoning tokens: `0`. Usage is provider-reported; reasoning tokens are not added again to completion totals.

Actual final response (unaltered):

```text
Hello! I'm doing well, thank you. How about you?

I'm here to help you negotiate your bills and services. Whether you want to compare offers, calculate potential savings, or check if a specific deal fits your budget, just let me know what you're looking for!
```

[Full structured recording and context](examples/reasoning-router/smoke-v1/direct_greeting.json).

### direct_calculation

Run: `9019d360-17fd-446c-a977-78a840c4d56d`. Status: `completed`. PlanCat invoked: **No**.

User:

> Calculate my savings if my internet bill decreases from $90 to $65.


Executor invocation durations (seconds): `[2.257051, 2.452573]`. Executor usage: `{"prompt_tokens": 2740, "completion_tokens": 109, "total_tokens": 2849}`; reported reasoning tokens: `0`. Usage is provider-reported; reasoning tokens are not added again to completion totals.

Actual final response (unaltered):

```text
Great news! If your internet bill decreases from $90 to $65, you would save:

*   **$25 per month**
*   **$300 per year**

Would you like help figuring out how to negotiate this rate with your provider?
```

[Full structured recording and context](examples/reasoning-router/smoke-v1/direct_calculation.json).

## Persistence, privacy and Studio

The trace extends the existing JSON `Run.planning` payload with a nested router summary; no new
SQL tables, additional writer or database reset was needed. Old PlanCat-only records and preference
records remain readable. Router/planner usage stays separate from existing executor-only call/token
aggregates. Total recorded execution duration includes their latency.

Full recording retains normalized visible router output after redaction. Metadata retains the
boolean as derived execution metadata and content-free metrics/configuration, not transcripts or
raw output. Recording off persists nothing. Raw router output and private model inputs do not enter
ordinary live transport. Router credentials participate in recorder and transport redaction.

Router `completed`, `fallback` (failed/invalid request handled with ON), `skipped` (explicit override),
`disabled`, `cancelled` and `interrupted` are distinguished. PlanCat has a separate invoked/disabled
state. Unknown timings remain unavailable, not zero. Recovery finalizes a running router even if
PlanCat was disabled. Historical inspection is read-only and does not trigger inference or tools.

The actual running Studio was opened in Chrome via Playwright against the dedicated verification
database. Default router ON / PlanCat OFF, independent model/think controls, configured mode with both
off, restored correction trace, light/dark themes and small viewport were checked. No inference
message was sent during historical inspection. See [browser evidence](examples/reasoning-router/smoke-v1/browser-inspection.json).

Actual screenshots (local, ignored by Git):

- [Settings](screenshots/reasoning-router-settings.png).
- [Historical correction and router trace](screenshots/reasoning-router-history.png).
- [Dark trace](screenshots/reasoning-router-dark.png).
- [Small viewport](screenshots/reasoning-router-mobile.png).

## Tests and package verification

| Verification | Actual result |
|---|---|
| YourMeow Python 3.13.12 | **274 passed, 1 skipped** |
| YourMeow Python 3.11.15 | **274 passed, 1 skipped** |
| Minimal environment without optional extras | **38 passed, 37 skipped** |
| NegoCat `.venv` | **22 passed** |
| NegoCat `.venv-wheel` | **22 passed** |
| Frontend Vitest | **50 passed** |
| Offline Playwright | **11 passed** |
| Real Studio browser inspection of recorded live data | Passed; **zero new inference submissions** |
| Local LM Studio | Six executions completed; actual classification failures retained |
| TypeScript/Vite production build | Passed |
| Ruff / Prettier / diff whitespace checks | Passed |
| Local sdist/wheel builds and wheel installation | Passed |
| Dependency checks | No broken requirements |

The model smoke used real inference and actual tools; the browser inspection opened those saved
records read-only. Optional PlanCat and false-routing/error/cancellation combinations were tested
with deterministic backends, not silently substituted into live output.

The first simultaneous Python/frontend verification attempt hit a build-artifact race: Vite had
removed `dist/assets` while a Python Studio test initialized `StaticFiles`. Rerunning after the
frontend build completed passed. The verification order was corrected; application behavior was
not rewritten to conceal this test-environment race. Earlier interrupted runs during implementation
are not counted as passing checks.

Coverage includes strict boolean output, provider/validation/timeout failure, no retries, ON fallback,
explicit bypass (including unused cloud-router permission handling), cancellation/deadlines,
optional planner precedence and invocation count, no repeated routing/planning across tool iterations,
concurrent sessions, history, recording off/metadata/full, credential exclusion/redaction, native
schema preservation through the existing profiler, restart recovery, generic notebook reuse and
legacy PlanCat/runtime paths.

The existing optional-dependency, M1–M4.5, session/export/replay and Preference Lab tests remain in
the regression suite. Candidate generation remains model-only and does not invoke this runtime's
router/planner or execute proposed tools.

## Implementation files

YourMeow additions: `yourmeow/planning/router.py`, `tests/test_reasoning_router.py`,
`tests/test_reasoning_router_studio.py`, `apps/studio/e2e/router.spec.ts`, this report,
`docs/reasoning-router.md`, and versioned smoke artifacts.

YourMeow updates: planning models/exports/model-only helper; optional runtime preflight/event contracts;
existing inference profiler's structured-call forwarding; session recorder/service/recovery privacy;
Studio protocol/registration/role-specific model discovery and credential handling; Settings/types/trace
components and tests; scripted browser fixture; legacy PlanCat browser expectation; architecture,
README and engineering notes. Existing earlier worktree changes were preserved.

NegoCat updates: consumer router defaults/injection/lifecycle, optional planner defaults, Studio/chat/
session CLI controls and model presets, consumer tests, new `examples/verify_reasoning_router.py`,
README. `verify_plancat.py` explicitly retains its direct-to-PlanCat scope for historical reproduction.

Neither the executor system prompt nor domain tools changed. No planner-completion tool, production
adaptive classifier, embedding router, fine-tuning, cache optimization, speculative decoding, chunked
prefill, KV quantization or voice implementation was added.

## Reproduction and manual testing

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
# http://127.0.0.1:8000 ; restart an older Studio process after installation.

python examples/studio.py --thinking off              # router inference bypassed
python examples/studio.py --thinking on               # router inference bypassed
python examples/studio.py --no-router                 # configured executor thinking
python examples/studio.py --planner                   # optional advisory plan as well as router
python examples/studio.py --no-router --planner        # original PlanCat-only Adaptive behavior
python examples/studio.py --planner --planner-thinking on

# Fresh output directory required; uses a separate temporary database:
python examples/verify_reasoning_router.py --output /private/tmp/new-reasoning-router-verification
```

Verification commands: `.venv/bin/python -m pytest -q`, `.venv311/bin/python -m pytest -q`,
`.venv-base/bin/python -m pytest -q`, Ruff lint/format, `python -m build` and `python -m pip check`;
consumer tests in `.venv` and `.venv-wheel`; frontend `npm test`, `npm run build`, `npm run format:check`
and `npm run test:e2e`. The macOS environment continues using locally rebuilt wheels, with no sys.path
workarounds. Installed source hashes/import locations were checked from a neutral directory.

Raw evidence: [summary](examples/reasoning-router/smoke-v1/summary.json),
[normalized request capture](examples/reasoning-router/smoke-v1/requests.json),
[manifest and temporary DB location](examples/reasoning-router/smoke-v1/manifest.json).
The capture is explicit synthetic verification data, not default transcript logging or training labels.

## Limitations and recommendations

- Liquid selected ON in every routed case; false→OFF is deterministic-tested but was not observed
  in this live sample. No claim of general classification accuracy is supported.
- Simple-case direct OFF was faster here, but controls were later and warmer; six executions do not
  isolate causal overhead or establish general performance. No percentile benchmark was performed.
- Optional combined PlanCat and router paths, failure fallback and cancellation are deterministic-tested;
  this new live smoke did not enable PlanCat or deliberately break the server.
- Reasoning support remains provider-aware. Unsupported executor thinking settings fail clearly rather
  than silently changing provider/model or retrying. LM Studio is the live-verified backend here.
- Server-side generation cancellation and already-running synchronous tool cancellation remain limited.
- Long context, a second resident model and memory pressure can offset a short router output. Peak
  memory, provider queueing and cache statistics were not measured.
- A valid plan or router result is advisory/classification output, not semantic grounding enforcement.
- Pipelined/streaming planning and execution, better routing prompts, embedding/classifier alternatives
  and a larger controlled evaluation are possible future work only.

For manual testing, inspect the actual decision rather than trusting a completed status. Keep the
requested default available, but compare `--thinking off` or `--no-router` for simple interactions.
The observed Liquid router is not yet evidence for an efficient or reliable adaptive policy.

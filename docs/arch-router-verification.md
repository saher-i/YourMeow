> Follow-up cleanup: the Liquid-era boolean-output prompt path and active verification example
> have since been retired. The results and implementation description below are historical evidence
> from the Arch integration. See [current configuration](arch-router.md) and
> [retirement note](liquid-router-retirement.md).

# Arch-Router integration and old-classifier cleanup

## Implemented outcome

NegoCat now defaults to **Arch-Router 1.5B Q4_K_M in LM Studio**, with Qwen 3.5 9B Adaptive execution
and PlanCat OFF. The router returns a named route, which the existing generic ReasoningRouter strictly
validates and normalizes. The LangGraph model/tools loop has not been replaced.

The earlier Python sequence-classifier implementation, thread worker, dispatcher, classifier extra,
CPU/MPS/threshold controls, classifier-specific tests and active evaluation scripts were removed.
Torch, Transformers and safetensors were uninstalled from YourMeow `.venv` and both NegoCat
`.venv`/`.venv-wheel` environments. Historical benchmark results, session data, preference data,
reports and read-only classifier trace metadata remain available. No user's database was used for tests.

A recoverable pre-cleanup code archive is retained locally:

```text
/Users/kitty333/.yourmeow/archives/transformers-router-20261128-111711.tar.gz
```

The old Hugging Face checkpoint cache was not deleted or loaded. It has no active inference path.
Legacy fields are retained only to read old traces; they are not serialized into new generative runs.
Earlier guides are marked historical rather than silently rewriting their measured results.

[Current API, architecture and launch guide](arch-router.md).

## Model and engine actually observed

- Official repository: [katanemo/Arch-Router-1.5B.gguf](https://huggingface.co/katanemo/Arch-Router-1.5B.gguf).
- File: `Arch-Router-1.5B-Q4_K_M.gguf`, **986,047,936 bytes**.
- LM Studio API key: `arch-router-1.5b.gguf`; architecture `qwen2`, format GGUF, quantization Q4_K_M.
- Loaded engine reported **llama.cpp**, context **8192**; model maximum **32768**.
- Executor remained `qwen/qwen3.5-9b`, MLX 4-bit, loaded context **8192**, engine `mlx-llm`.
- The server snapshot reports existing Flash Attention enabled and GPU KV-cache offload enabled for
  Arch-Router. We did not change those settings or independently measure GPU offload/utilization.
- Router: temperature 0, output budget 32, model/request deadline 15s in NegoCat. The standalone
  comparison used a 30s timeout, with no timeouts observed. Executor settings remain 4096 output tokens,
  temperature 0, model timeout 180s and execution limit 300s.

The authorized download started before the user paused implementation and finished before the pause
was processed. The user subsequently loaded Arch-Router in LM Studio. No model-load/unload command,
server restart, persistent setting adjustment or inference optimization was performed afterward.
No extra models were downloaded. The model's custom
[Katanemo Community License](https://huggingface.co/katanemo/Arch-Router-1.5B.gguf/blob/main/LICENSE)
was inspected; weights are not bundled or redistributed with YourMeow. This is local development,
not a commercial deployment or a claim of Apache licensing.

## Architecture and normalized decisions

```mermaid
flowchart TD
    U[User request] --> X{Explicit executor mode?}
    X -->|Always ON/OFF| E[Existing Qwen LangGraph runtime]
    X -->|Adaptive| R[ReasoningRouter]
    R --> B[Existing LiteLLMBackend]
    B --> L[LM Studio / Arch-Router GGUF]
    L --> V[Strict named-route validation]
    V -->|thinking_off| O[Request-scoped OFF]
    V -->|thinking_on| N[Request-scoped ON]
    V -->|other / invalid / failure| F[Recorded fallback ON]
    O --> P[Independent optional PlanCat]
    N --> P
    F --> P
    P --> E
    E --> T[Registered tools and subsequent model invocations]
    T --> E
    E --> S[Existing recorder and Studio traces]
```

The optional generic `route_format='named_routes'` extends RouterConfig. Its existing default
`boolean` remains available for compatible generative consumers. The model ID is configured by
NegoCat, never hardcoded in YourMeow's runtime. Two short, configurable descriptions define
`thinking_on` and `thinking_off`. The input uses `<routes>` and ordered `<conversation>` data in a
single user message, matching the model's documented interface pattern with original prompt wording.
No agent-specific amounts, keywords, regex rules or expected evaluation answers enter production code.

The output schema allows exactly `{"route":"thinking_on"}`, `{"route":"thinking_off"}` or
`{"route":"other"}`, with no additional fields. `other` is preserved as a selected route but causes
`unmatched_route` fallback ON. Unknown labels, malformed JSON, truncated/empty completions, tool
proposals, timeouts and provider failures are also conservative ON without retry. Cancellation stops
execution, not fallback. Explicit executor overrides skip routing. Optional PlanCat still runs if
explicitly enabled and remains advisory; its failure selects ON in Adaptive.

No domain tools are passed to routing. At most one router invocation precedes the existing graph,
and thinking is fixed per request rather than shared mutable configuration. Full user/tool protocol
history remains the executor's context. Planning, schema validation, tool execution and limits retain
their existing ownership. No artificial completion tool or phased protocol was introduced.

## Independent routing evaluation: 12 cases

The unchanged fixture set was selected before these predictions. It originated in M4.8.2 and is
retained as [the same twelve cases](examples/arch-router/routing-cases-v1.json). Expected ON/OFF
labels are **provisional developer judgments**, not evidence that thinking empirically improves
correctness. One request per case, sequential, native constrained JSON, no executor or domain tools,
no retries or confidence-threshold tuning. This is not a benchmark percentile/throughput campaign.

| Case | Provisional expected | Actual selected route | Router latency |
|---|---|---|---:|
| Greeting | OFF | thinking_off | 1187.8 ms |
| Capital-of-France fact | OFF | thinking_off | 314.7 ms |
| Translate a short sentence | OFF | thinking_off | 209.3 ms |
| Summarize office announcement | OFF | thinking_off | 204.8 ms |
| Savings $90 → $65 | OFF | thinking_off | 182.3 ms |
| Current bill supplied, target missing | OFF | thinking_off | 160.2 ms |
| Multiple offers and conflicting constraints | ON | thinking_on | 141.5 ms |
| Dependent costs, break-even and cancellation fee | ON | thinking_on | 142.6 ms |
| Correct budget, contract limit and setup fee | ON | thinking_on | 162.8 ms |
| Recall a previous savings result | OFF | thinking_off | 142.7 ms |
| “Can you help me get a better deal?” | OFF | **thinking_on** | 186.0 ms |
| Introductory rates, credits and counteroffer arithmetic | ON | thinking_on | 141.0 ms |

**11/12** match those expectations. The ambiguous request is a disagreement, retained unchanged.
The dependent constraint case that the previous CPU classifier assigned OFF now receives ON.
However, this does not establish that Arch-Router is a calibrated or generally more accurate
thinking-benefit predictor. Its original training target is preference/domain/action routing; the
ON/OFF descriptions adapt that task. It generates no classification probabilities in this integration.

The historical classifier also matched 11/12 (different disagreement); Liquid matched 4/12 on this
set. Those were earlier measurements, not freshly controlled head-to-head tests. Do not infer a
statistically significant quality or latency improvement from these small, differently timed samples.

[Exact prompts, normalized outputs, usage and timings](examples/arch-router/routing-v1/results.json),
[model/loaded-engine snapshot](examples/arch-router/routing-v1/server-models.json).

## Complete NegoCat executions

Four adaptive turns plus two direct OFF controls were recorded using a dedicated temporary SQLite
DB. The correction continues the successful complex conversation. A seventh, explicitly identified
warm greeting was measured afterward in a new session/database, rather than silently rerunning a
failed case. All seven executions completed; no model output was edited and no failed model run was
retried. PlanCat was not invoked.

| Case | Actual route | Applied thinking | Router s | Total execution s | Model/tool calls |
|---|---|---|---:|---:|---:|
| Initial greeting | thinking_off | OFF | .474 | 25.365 | 1 / 0 |
| Savings $90 → $65 | thinking_off | OFF | .230 | 6.523 | 2 / 1 |
| Complex negotiation | thinking_on | ON | .206 | 85.993 | 3 / 5 |
| Corrected constraints | thinking_on | ON | .983 | 69.127 | 3 / 4 |
| Direct greeting | No router call | OFF | — | 2.787 | 1 / 0 |
| Direct savings | No router call | OFF | — | 5.003 | 2 / 1 |
| Separate warm adaptive greeting | thinking_off | OFF | .678 | **4.295** | 1 / 0 |

Totals wrap SessionService execution including recording. They are not server-only inference.
The initial greeting's executor invocation alone took 24.846s; routing was .474s. Qwen was reported
loaded in before/after snapshots, so model loading is not an established cause. Startup/cache/memory
state and other host work were not experimentally isolated. The warm result is one observation,
not an average, latency guarantee or percentile.

The direct greeting/calculation controls have **identical first executor input messages** to their
adaptive counterparts, verified from captured requests. Both request `reasoning_effort='none'`;
no router advice is inserted into ordinary conversation history. Controls run later, with potentially
warmer state. The adaptive savings total exceeds direct OFF by ~1.52s, although its router took .230s;
provider variability accounts for the fact that this difference is not a pure routing-overhead measure.
No new paired complex ON/OFF executor study was performed.

### Actual correctness inspection

- Greeting: appropriate conversational reply, no tools.
- Savings: actual `calculate_savings(90,65)` returned **25 monthly / 300 annual**; final response agreed.
- Complex: current $120 bill; A $70/month + $180 setup/24 months violates a 12-month cap. B $80/month,
  no setup/12 months and C $65/month + $300 setup/12 months satisfy the $85 budget. Compared first-year
  cost, selected B at **$960** versus C **$1080**. Hypothetical $75 saves **$45/month / $540/year**.
- Correction: revised budget $70 and C setup $120 preserved in actual subsequent tool calls. A fails
  contract, B fails budget, C is eligible at **$900 first-year cost**. Hypothetical $75 is over budget.
  The response correctly distinguishes confirmed eligibility and a hypothetical offer. It suggests
  negotiation or relaxing constraints rather than claiming an external negotiation has occurred.
- All recorded tool executions completed without tool errors in these smoke cases. A successful
  execution is still not a general task-quality guarantee; this was transparent inspection, not an
  LLM judge or a complete negotiation quality rubric.

The actual outbound capture contains **four router requests**, each with tools disabled and native
`response_format=json_schema`, using `lm_studio/arch-router-1.5b.gguf`. Separate executor calls use
Qwen with requested thinking ON/OFF according to the decision. No planner inference occurred.

[Summary](examples/arch-router/smoke-v1/summary.json),
[actual normalized outbound requests](examples/arch-router/smoke-v1/requests.json),
[session/run/model/tool records](examples/arch-router/smoke-v1/),
[warm greeting](examples/arch-router/warm-greeting-v1/summary.json).

## Studio, privacy and historical compatibility

The existing monochrome settings now expose Router output format (Named routes or Boolean), the
registered/discovered model list and custom model ID. PlanCat and executor controls remain independent.
The removed classifier implementation/device/threshold controls are absent. Run details shows the
selected route, normalized decision, applied executor mode, status, latency and available token usage.

Historical read-only inspection and refresh use stored records, never inference. Legacy classifier
records are identified as historical, not mislabeled as current named-route inference. No new SQL
schema, checkpoint or persistence subsystem was added. Raw historical exports remain untouched.

Full recording retains redacted private routing input and output. Metadata mode excludes them;
temporary mode writes nothing. Ordinary WebSocket projections exclude private prepared input/raw
routing output. Existing policy, redaction, credentials, session isolation and Preference Lab protections
remain in force. Generic redaction retains its existing best-effort limitations.

Actual screenshots (new ignored local artifacts):

- [Light historical trace](screenshots/arch-router-trace-light.png)
- [Dark historical trace](screenshots/arch-router-trace-dark.png)
- [Router settings](screenshots/arch-router-settings.png)
- [Small viewport settings](screenshots/arch-router-settings-mobile.png)

Screenshot inspection restored the real recorded savings execution and submitted no messages.
The separate live browser suite exercised actual inference, tool execution, follow-up history and an
unreachable endpoint. It passed both enabled tests; two additional gated live tests remained skipped.

## Verification results

Captured outputs and Git inventories: [verification logs](examples/arch-router/verification-logs/).

| Check | Actual result |
|---|---|
| YourMeow Python 3.13.12 | 290 passed, 1 skipped |
| YourMeow Python 3.11.15 | 290 passed, 1 skipped |
| Minimal base environment | 38 passed, 38 skipped |
| NegoCat `.venv` / `.venv-wheel` | 22 passed each |
| Frontend unit tests | 53 passed |
| Offline browser | 12 passed |
| Enabled live browser tests | 2 passed, 2 gated tests skipped |
| Ruff lint/format, Prettier, frontend production build | Passed |
| Local package builds and installed-source verification | Passed |
| pip checks in all five environments | Passed |

Classifier-specific tests were removed with that implementation, not reported as still passing.
Sixteen focused named-route tests were added: real graph normalization, native schema, ordered
context, invalid/unmatched/truncated output, conservative fallback, explicit overrides, optional
PlanCat, full/metadata/off recording and legacy metadata serialization. Existing router cancellation,
concurrency, tool-loop, privacy and Studio regressions continue to pass. New browser coverage verifies
named selection and read-only history restoration. Default tests use scripted responses, not servers.

```bash
# YourMeow
.venv/bin/python -m pytest -q
.venv311/bin/python -m pytest -q
.venv-base/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m build

cd apps/studio
npm test
npm run build
npm run format:check
npm run test:e2e
# Against the dedicated verification server:
STUDIO_LIVE=1 STUDIO_LIVE_URL=http://127.0.0.1:8033 npx playwright test e2e/live.spec.ts

# NegoCat
.venv/bin/python -m pytest -q
.venv-wheel/bin/python -m pytest -q
.venv/bin/python -m build
```

CI's classifier-only dependency combination and Torch installation step were removed; existing
optional dependency combinations and browser workflow remain. Remote CI was not executed.

## Files, cleanup boundary and remaining limitations

YourMeow changes: `planning/models.py`, `planning/router.py`, `planning/contracts.py`, exports;
`runtime/graph.py` trace-format metadata; `studio/protocol.py`, `studio/server.py`; optional dependency
and CI cleanup; frontend Settings/Trace/types and their tests; named-route test module, Studio fixture,
new named-route browser case, routing evaluation example; README, architecture, current guides and
engineering lessons. Removed classifier implementation, dispatcher, controls/tests/browser case and
old active evaluation script. Private recorder filtering remains because it protects legacy and new
routing prompts alike. Generic inference metrics retain legacy metric names for historical reads.

NegoCat changes: router defaults/configuration in `negocat/agent.py`; Studio/CLI setup; optional-extra
cleanup; consumer tests; new `examples/verify_arch_router.py`; README. The older generative verification
script still explicitly uses Liquid to reproduce historical behavior, but Liquid is not the default
or a separate active inference implementation. Domain prompts and tools were not changed.

The user's existing Studio on port 8000 was left running and must be restarted to apply the new
Python package/defaults. Verification used port 8033 and a separate temporary DB; no user session DB
was opened or migrated. The user-loaded Arch-Router/Qwen instances and persistent LM Studio settings
were left alone. Nothing was committed, pushed, tagged, published or deployed.

Limitations: route-description adaptation is not trained specifically on Qwen thinking benefit;
one provisional routing disagreement; no calibration or complex paired quality study; variable Qwen
latency dominates long tasks; growing context can exceed the loaded server window; provider-side
cancellation remains unverified. Named JSON correctness is structural, not semantic grounding.
LM Studio owns loading, execution acceleration and cache behavior; no speedup from unmeasured engine
features is claimed. Future evaluation should use paired identical-state outcomes before tuning or
training a policy. No voice, automatic escalation, pipeline planning or inference optimization was added.

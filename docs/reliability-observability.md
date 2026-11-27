# Reliability and model invocation inspection · 2026-11-27

This is an incremental M3/M4/M4.5 improvement. It adds a measured NegoCat instruction baseline
and read-only model-call inspection. It does not implement M5, evaluation infrastructure,
training, a semantic verifier or a second agent loop. The living
[engineering lessons](engineering-lessons.md) explains the broader decisions and interview cases.

## Findings and scope

The observed target-zero failure is a semantic grounding failure. The model supplied zero
before execution; both arguments were valid numbers and neither had a schema default.
The Python calculation and result correlation were correct. Infrastructure completion did
not mean the user requested or succeeded at that calculation.

The supplied incident run `883292e7-f472-41f4-92a7-a205962ef740` and its 848/706ms model
durations, 0.173ms tool duration, 1.583s total, 1622 prompt/101 output tokens are user-reported
evidence. We did not query or alter the user's actual session database. A fresh unchanged
baseline independently reproduced the target-zero behavior, with its own preserved IDs.

Implemented changes:

- NegoCat's concise prompt separates information from actions, requires established tool
  arguments and asks clarification when missing. All three tool descriptions explain when
  to use them and which facts/constraints must be established.
- Argument descriptions survive generic `Annotated[..., Field(description=...)]` schema
  generation. Required arguments and optional fee/contract semantics are unchanged; zero
  remains legitimate. No schema coercion or conversation regex guard was added.
- Studio groups model invocations and correlated tool executions. Expand Input, Output,
  Tool definitions, Decision and Metrics; widen the panel and copy permitted JSON.
- The existing run retrieval API supplies retained records. Live temporary views use only
  existing public events. Raw chronological events remain accessible.
- Optional typed, content-free request provenance records SDK-boundary tool configuration.
  Older records default to unavailable, with no database migration/new tables.

## Tool-choice investigation

1. Code inspection: LiteLLMBackend._params adds tools but **does not supply tool_choice**.
   Provider resolution sets retries=0/drop_params=false/caching=false and native LM Studio
   resolution, not a forced-tool policy. There is no framework tool_choice config field.
2. Installed LiteLLM 1.106.12 was exercised through the actual connector, with a loopback
   forwarding probe. It captured only allowlisted JSON body fields, never headers, API keys
   or arbitrary HTTP objects. All inputs were synthetic evaluation cases.
3. Across **72 requests**, the actual HTTP JSON reaching the local provider omitted
   tool_choice. LiteLLM did not add a forced choice on this tested path.
4. The same requests produced normal text for greetings and some clarification cases while
   tools were available. Tool calling was therefore not universally forced on this path.

No tool-choice behavior was changed. Provider-internal defaults are **unknown**, not recorded
as verified auto. The new request provenance says `boundary=litellm.acompletion`,
`tools_enabled=true`, `tool_choice_supplied=false`, `tool_choice=null`,
`provider_effective_tool_choice=null`. This is an observable SDK fact, not per-run packet
capture. Direct/streamed execution share the same parameter builder. Other provider paths
remain unverified live, and unsupported parameters are not injected indiscriminately.

Provider conventions differ; the official
[LiteLLM completion parameters](https://docs.litellm.ai/docs/completion/input) and
[function calling](https://docs.litellm.ai/docs/completion/function_call) documentation were
consulted via Context7. We relied on actual installed-code/request observations for this
local finding, rather than treating general documentation as proof of server behavior.

## Controlled ablation

**Configuration:** LM Studio at 127.0.0.1:1234/v1, liquid/lfm2.5-1.2b, temperature 0,
max output tokens 512, same three available tools, no explicit tool_choice, no application
cache or request retry. The existing inference server was not restarted or reconfigured.
The loopback probe forwarded to the same endpoint for all experiments.

**Design:** One pass each through 18 fixed cases: six missing-information/first-turn inputs,
three complete savings requests, one fixed multi-turn second-turn context, two offer comparisons,
two budget checks, a supported zero offer and three non-actionable messages. The second-turn
assistant clarification is an explicitly fixed fixture, identical across experiments, not
an idealized substitute for an actual prior model result. The six missing-information cases
include the original wording and variations involving internet, phone and electricity bills.

- **A:** Original prompt + original tool schemas/descriptions, captured before edits.
- **B:** Improved prompt + original schemas/descriptions.
- **C:** Original prompt + improved schemas/descriptions.
- **D:** Improved prompt + improved schemas/descriptions, selected final configuration.

No tools executed during the 72 model-only calls. These are ablations with differing input
contexts, **not preference pairs** and not a DPO dataset. Raw outputs/failures were retained
once; no retry-until-success or hidden judge was used. The original snapshot is immutable.

### Metrics and denominators

| Metric | Definition |
| --- | --- |
| Expected selection /18 | Exactly the expected tool name/count on action cases, or no call on no-tool cases; this is a strict structured contract, not subjective helpfulness |
| Established arguments /9 | One correct action call with supplied amounts/constraints and no invented nonzero fee/contract terms; documented zero/unspecified defaults are permitted assumptions |
| Unnecessary calls /9 | No-tool cases with any proposed tool call |
| Unsupported argument calls /requested calls | Calls violating the established-argument contract; no-tool proposals count as unsupported |
| Relevant clarification /6 | Transparent author inspection of six missing-information cases: tool-free response asks for genuinely missing information; no additional LLM judge or human preference label |
| Mean tokens | Actual provider-reported per-request prompt/completion tokens across 18 requests |
| Median latency | Measured per-request wall duration through the connector/probe, milliseconds |

| Experiment | Selection | Arguments | Unnecessary | Unsupported arguments | Clarification | Mean input/output tokens | Median ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 13/18 | 8/9 | 5/9 | 6/14 | 1/6 | 763.9 / 39.7 | 590.4 |
| B | 13/18 | 9/9 | 5/9 | 5/14 | 1/6 | 863.9 / 51.0 | 697.1 |
| C | 13/18 | 9/9 | 5/9 | 5/14 | 1/6 | 1112.9 / 49.9 | 620.8 |
| D | 14/18 | 9/9 | 4/9 | 4/13 | 2/6 | 1212.9 / 51.9 | 637.9 |

Each configuration made 18 model calls and zero tool executions. Final response correctness
and end-to-end task success are unavailable in isolated model-only trials; they are not
filled with invented zeroes. Separate runtime observations appear below.

Clarification inspection found the electricity case appropriate in A–D, plus the phone case
in D. All four still called tools for the original bill statement, its $120 paraphrase, the
missing-amounts question and the fixed multi-turn first message. The original baseline also
invented `contract_months=12` for the $75 offer when no term was supplied; B–D did not in this
sample. All configurations allowed the supported zero offer.

The combined configuration improved expected selection by one case, with +449 mean input
tokens and an observed +47.4ms median relative to A. D had the best selection and tied best
argument score, so it was retained rather than choosing the longest prompt automatically.
The prompt grew from 26 to 110 whitespace-delimited words (162 to 724 characters); argument
descriptions and tool schemas account for most additional input tokens.

This is a tiny development set, one trial per case/configuration and one small checkpoint.
Experiment order, unknown server prefix caching and different output lengths confound causal
latency conclusions. There is no statistical-significance or generalization claim. D still
fails the core example. Prompting is a baseline, not an enforced semantic policy.

### Preserved data and reproducibility

[A.jsonl](examples/reliability/A.jsonl), [B.jsonl](examples/reliability/B.jsonl),
[C.jsonl](examples/reliability/C.jsonl), [D.jsonl](examples/reliability/D.jsonl) retain exact
prompt, tools, message context, model settings, fingerprints, normalized outputs/tool calls,
finish reasons, usage, latency and allowlisted outbound bodies. The proxy port varies by
process; the configured real local target remains recorded. Prompt fingerprints here hash
the literal prompt string; M4 prompt fingerprints hash its canonical system/developer message
list. They identify different representations and should not be compared as the same hash.

[baseline.json](examples/reliability/baseline.json) preserves the original prompt and all tool
schemas. [cases.json](examples/reliability/cases.json),
[structured metrics](examples/reliability/structured-metrics.json) and
[inspection notes/metrics](examples/reliability/summary.json) describe scoring. Unsupported
arguments are an evaluation label here, not a newly implemented runtime enforcement policy.
No real user transcript or credential is in these synthetic artifacts.

### Actual remaining output

D's $120 case explicitly said it used target zero despite no target being provided.
The missing-amounts input produced invented current 120 and target 80. The original $90
case still proposed `{current_bill:90,target_bill:0}`. These outputs were not corrected.
The model still sometimes asks unnecessary questions after greetings/thanks; no subjective
quality score is inferred from those replies. Different model/checkpoint/cloud experiments
and held-out evaluation remain unverified.

## Exact instruction versions

### Original system prompt

```text
You are NegoCat, an AI agent that negotiates bills and services on behalf of users. Ask about their goals and constraints before proposing a negotiation strategy.
```

### Selected combined system prompt

```text
You are NegoCat, an AI agent that helps users negotiate bills and services.
Understand the user's goals and constraints before proposing a strategy.
Distinguish information the user provides from actions they request.
Call a tool only when needed for the request and every required argument is established in the conversation or trusted tool results.
Never invent missing values or assume numerical defaults. If information is missing, ask a concise clarifying question instead of calling a tool.
When the user simply provides information, acknowledge it and ask what they want to achieve before taking action.
Use actual tool results accurately. Do not invent savings, offers, fees, contract terms, or negotiation outcomes.
```

### calculate_savings descriptions

Original:

```text
Calculate monthly and annual savings between current and target monthly bills.
```

Improved:

```text
Calculate monthly and annual savings between known current and target monthly bills.

Use when a savings calculation is requested and both amounts are established.
If either amount is unknown, ask for clarification; do not invent a value.
```

### compare_offers descriptions

Original:

```text
Compare first-year cost assuming twelve monthly payments plus upfront fees.
```

Improved:

```text
Compare known offers against a known current bill using twelve monthly payments plus fees.

Ask for missing bill or offer prices. Never invent fees or contract terms.
Omitted fees are assumed zero for arithmetic and omitted contract length is unspecified;
disclose these assumptions rather than presenting them as confirmed offer facts.
```

### validate_offer descriptions

Original:

```text
Check an offer against explicit monthly budget and contract-length constraints.
```

Improved:

```text
Check a known offer against the user's established budget and optional contract limit.

Ask for missing offer price or budget. Do not invent constraints or offer terms.
Omit max_contract_months when the user has supplied no contract-length constraint.
```

Exact individual argument descriptions and unchanged required/default schemas are retained in the linked snapshots. No few-shot examples were added.

## Model invocation observability

```mermaid
flowchart LR
    Runtime[Existing runtime] --> Observer[ExecutionContext / SessionRecorder]
    Observer --> Policy[RecordingPolicy]
    Policy --> Records[Existing M4 invocation/tool/event records]
    Records --> API[Existing GET /api/runs/id]
    API --> Groups[Read-only invocation grouping]
    Groups --> UI[Expandable model/tool cards]
    Runtime --> Live[Existing safe live events]
    Live --> UI
```

Opening the trace panel fetches existing records; running recorded runs are polled every
500ms. The request aborts/ignores stale responses when the selected run changes. There are
no new tables, orchestration nodes or trace persistence implementation. Data loads per run
when the panel opens, not per individual card; finer loading can follow if large runs need it.

Model cards show number, model, status/outcome and duration; ordered roles/system/user/
assistant/tools; available schemas; configuration, prompt fingerprint and known provenance;
text plus original structured tool requests; finish reason and sanitized errors; IDs, token
usage, duration and measured first-token latency. JSON is React-rendered text with restrained
syntax emphasis, never injected HTML. Copy controls copy only permitted displayed data.

Tool grouping uses **run + invocation UUID + execution UUID**. Original provider IDs are
displayed, not treated as global keys. Next-input result correlation checks retained ordered
assistant-request/tool messages in the next matching invocation. Reused IDs across turns,
multiple calls/rounds and absent results remain distinct. A blocked proposal is explicitly
not an execution. Known unknown-tool/invalid-argument failures without a start are shown as
rejected; arbitrary failures are not assumed to be validation rejections.

Routing labels are derived from observed node entries and subsequent calls, not hidden
reasoning or an invented semantic justification. Successful finalization is shown as
`run → END`; this does not claim that every intermediate custom graph edge was observed.
Model requests and actual execution records remain separate. Run status is shown even when
a completed model call requested tools that a run limit prevented from starting.

### Privacy and compatibility

Full records display retained redacted data; redaction/incompleteness is identified.
Metadata records show metrics/status but no reconstructed transcript or output. Temporary
sessions make no private-record detail request and use only already-public live events.
Provisional chunks are not shown as completed invocation output. Unknown values show unavailable.
No new captures are silently enabled to populate cards.

RequestProvenance is an optional typed content-free field on RuntimeEvent/ModelInvocation.
It is absent/None on older records, excluded from ordinary transport/event payload duplication,
and cleaned by recording policy. Existing full recorded invocations remain eligible for
Preference Lab; historical prompt/tool context and fingerprints are not rewritten. Original-
versus-generated comparisons still send the same stored input to both candidates, regardless
of the current NegoCat prompt. Native/DPO export validation semantics remain unchanged.

## Actual live Studio verification

Used the existing LM Studio process and a dedicated temporary database at
`/private/tmp/yourmeow-reliability/studio.sqlite3`, with an audited verification host on port
**8010**. The user's existing Studio on 8000 and inference server were not stopped or restarted.
The audit wrapper counts model requests/tools and delegates to the existing connector/runtime.

| Scenario | Actual result |
| --- | --- |
| Explicit 90→65 calculation | 2 model calls, 1 tool, actual 25/month and 300/year; next invocation retained the exact matching tool result; final response used both correctly |
| Original bill statement, improved prompt | 2 model calls, 1 tool; target zero was still invented and the final answer described unsupported savings to zero |
| Two calculations, 90→65 and 100→80 | 2 model calls, 2 tool executions; actual results 25/300 and 20/240; final response reported both correctly |
| Refresh/historical expansion | Model request counter 15→15, tool counter 6→6; exact IDs/history restored without execution |
| Own verification host restart | Same saved run restored as 2 model cards; fresh audit stayed 0 model requests / 0 tools |
| Metadata-only | Retained messages/response/tool definitions null; card explained missing content |
| Temporary | Permitted live-event view only, no private input retrieval |
| Cancel active request | Recorded run cancelled with 1 model call, no tools; available trace retained |
| Unreachable endpoint | Existing opt-in live browser error test passed without disconnecting LM Studio |
| Desktop/dark/390px view | Actual rendered cards inspected/captured; no horizontal overflow |

On the explicit calculation, recorded run `22c8b02a-af9a-43e1-8411-63ef84e4ffd9` measured
1.2675s total, invocation durations 768.6/484.2ms and first text-token latencies 516.4/113.9ms.
Actual aggregate usage: 2535 prompt, 82 output, 2617 total tokens. Invocation duration includes
the existing awaited observation boundary; it is not a raw GPU inference-only timing.

Task-level criteria on the three full, non-cancelled domain scenarios above succeeded in
**2/3** (explicit arithmetic and both requested scenarios; original statement failed intent).
Infrastructure completion was **3/3**. These small live scenario counts do not define a broad
task-success benchmark or fill model-only ablation metrics.

Actual [correct run](examples/reliability/correct-run.json),
[remaining failure](examples/reliability/original-case-improved.json),
[two-tool run](examples/reliability/multiple-tools.json),
[metadata record](examples/reliability/metadata.json),
[cancelled record](examples/reliability/cancelled.json), and
[browser audit](examples/reliability/browser-summary.json) are retained as synthetic evidence.
The separate [restart audit](examples/reliability/restart-inspection.json) verifies restoration
after restarting only the owned temporary host, using the latest installed wheels.
Browser harness setup initially selected mode after New chat, thereby creating temporary
conversations as the existing UI specifies; it was corrected to select mode first. Those
setup attempts are not extra successful trials or replacements for ablation observations.

![Actual expanded model call 1](screenshots/reliability-model-call-1.png)

![Actual expanded model call 2](screenshots/reliability-model-call-2.png)

![Actual historical invocation](screenshots/reliability-historical.png)

Also captured [dark](screenshots/reliability-dark.png) and
[mobile](screenshots/reliability-mobile.png). `docs/screenshots/` remains ignored per the
user's request; captures are local artifacts, not forced into Git.

## Verification results

Environment: Python 3.13.12 and 3.11.15, LiteLLM 1.106.12, LangGraph 1.2.24, Pydantic 2.14.4,
aiosqlite 0.22.1, FastAPI 0.165.0; existing React 19.3.1/TypeScript 7.0.2/Vite 8.3.8 and
Vitest 4.1.12/Playwright 1.65.1. No new runtime dependencies.

```text
YourMeow .venv/bin/python -m pytest -q
154 passed, 1 skipped in 2.88s
YourMeow .venv311/bin/python -m pytest -q
154 passed, 1 skipped in 3.05s
YourMeow .venv-base/bin/python -m pytest -q
23 passed, 29 skipped in 0.33s
NegoCat .venv/bin/python -m pytest -q
12 passed in 2.80s
Studio npm test
36 passed (5 test files)
```

The opt-in live Python skip and missing-optional-dependency base skips are intentional.
New tests cover safe SDK provenance, old-record defaults, annotated descriptions without
coercion, read-only full/metadata retrieval, repeated IDs, failures/limit-blocked calls,
grouped views, exact input ordering, JSON copy, missing content, cancellation and stale
async selection. Existing M1–M4.5 tests, preference no-execution/export checks and browser
journeys are retained.

Ruff lint/format and pip checks passed in both development environments. Prettier passed.
The frontend production build passed (2406 modules; CSS 43.31kB, JS 472.28kB before gzip).
An initial parallel Python-test/frontend-build run hit Vite's temporary removal of dist/assets;
serial verification passed. This was a verification scheduling race, not a model/runtime fix.
Final browser/build/wheel results are recorded in the verification addendum below.

### Final verification addendum

```text
npm run test:e2e
8 passed (13.3s)
STUDIO_LIVE=1 STUDIO_LIVE_URL=http://127.0.0.1:8010 npm run test:e2e
2 passed (9.0s)
python -m build  # YourMeow
Successfully built yourmeow-0.1.0.tar.gz and yourmeow-0.1.0-py3-none-any.whl
python -m build  # NegoCat
Successfully built negocat-0.1.0.tar.gz and negocat-0.1.0-py3-none-any.whl
```

Both wheels were rebuilt/reinstalled into NegoCat's `.venv` and separate `.venv-wheel`.
`pip check` passed. Neutral-directory imports resolved to the respective site-packages,
including the new RequestProvenance, selected prompt and generated argument descriptions.
The base wheel imported mock/preferences/provenance without optional SDK/runtime/web/storage
dependencies. NegoCat's final installed-wheel tests passed again: 12 passed in 2.31s.
Ruff/Prettier/diff checks passed. Local screenshots remain ignored; existing tracked screenshot
baselines overwritten by regression scripts were restored from the unchanged index.
Owned synthetic verification sessions were deleted after archival. Nothing was committed,
pushed, tagged, published, publicly deployed, downloaded as a model, or sent to paid inference.

## Files changed

YourMeow: `core/models.py` and public export for optional RequestProvenance;
`backends/litellm.py` safe SDK metadata; runtime models/graph observer instrumentation;
session models/recorder optional provenance; Studio privacy projections; tool schema
Annotated preservation; `Trace.tsx`, new `invocations.ts`, scoped CSS and App recording-mode
prop; frontend/backend/browser tests and configurable live test URL; README/Studio docs,
this report, engineering lessons, AGENTS instructions and synthetic evidence files.

NegoCat: `prompts.py`, `tools.py` descriptions/annotations; new model-only
`examples/evaluate_reliability.py`; audit wrapper forwards optional provenance;
consumer prompt assertions and new reliability tests; README. Prior uncommitted/staged
M4.5 work was preserved, not attributed as new changes here.

## Run and reproduce

Rebuild/install local wheels because this macOS consumer uses regular wheel installs:

```sh
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/python -m build
cd apps/studio
npm run build
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python -m build
.venv/bin/python -m pip install --no-deps --force-reinstall ../YourMeow/dist/yourmeow-0.1.0-py3-none-any.whl dist/negocat-0.1.0-py3-none-any.whl
.venv/bin/python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3 --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
```

An already-running Python host must be restarted by its owner to load updated Python code.
Open http://127.0.0.1:8000, choose Full **before** New chat, send a message, then inspect
Run details → Invocations. The old server was deliberately not restarted automatically.

Read preserved ablation metrics offline:

```sh
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python examples/evaluate_reliability.py --output ../YourMeow/docs/examples/reliability --summarize
```

For new experiments, `--output NEW_FOLDER --experiments A` snapshots the then-current
baseline; after intentional prompt/schema changes, `--experiments B,C,D` mixes those exact
snapshots. A new run after this change is not automatically the historical original baseline.
The script refuses existing observation files. Use a new folder, not the user's database.

Regression commands are standard pytest/Ruff, `npm test`, `npm run format:check`,
`npm run build`, `npm run test:e2e`. Live regression against an independently started temporary
host uses `STUDIO_LIVE=1 STUDIO_LIVE_URL=http://127.0.0.1:8010 npm run test:e2e`.

## Future work and limits

There is no contextual tool policy hook today between default schema validation and execution.
Native custom graph/tool-node replacement is available. A future optional consumer-injected
policy could inspect validated calls/context and return structured allow/deny results. It
should distinguish permission from heuristic grounding and avoid extra inference by default.
No LLM verifier or regex conversation parser was introduced here.

MeowEval should separate intent, selection, grounding, execution and final-response metrics
with held-out repeated trials. JudgeCat could annotate preserved failures with explicit AI
provenance; no automated judge exists now. SFT/DPO need filtered, semantically valid examples,
not every completed run or prompt-ablation row. Training is not implemented.

M5 must revisit prompt/schema token cost, first-token/audio latency, provisional output,
recording backpressure and cancellation. Stream/task cancellation does not prove inference
server or synchronous workers stopped. Custom graph edges not recorded by current events
cannot be reconstructed with certainty. No claim of guaranteed semantic correctness is made.

> Historical M4.8.2 evidence. The Transformers classifier implementation, dependency extras,
> evaluation scripts and active Studio controls were removed at the user's request. Results below
> are preserved unchanged. Current routing uses LM Studio; see [Arch-Router](arch-router.md).

# M4.8.2 — Classification reasoning router: implementation and verification

## Result and recommendation

Implemented an interchangeable local sequence-classification router while retaining Liquid generation,
optional PlanCat and the existing LangGraph executor. NegoCat's **provisional development default** is
now CPU classification, no confidence threshold, PlanCat OFF, Qwen Adaptive. Explicit ON/OFF still
bypasses classification. The framework has no fixed model ID or negotiation rules.

The classifier matched **11/12 provisional developer routing expectations**, versus Liquid's **4/12**.
It was not perfect: a dependent fee/budget/contract problem received OFF when ON was expected.
These are judgments about expected benefit, not demonstrated correctness benefits or a calibrated
accuracy estimate. Multi-turn and negotiation are outside the documented training domain. This
small result supports a reversible manual-testing default, not an enforceable reliability policy.

All four adaptive smoke executions completed. Tool calculations/eligibility were correct in the
inspected examples, but the corrected final answer overreached by saying the user “must proceed”
and that a counteroffer “cannot be negotiated.” An over-budget hypothetical is ineligible under
current constraints; the model should not imply negotiation itself is impossible. Outputs are retained.

No training, inference-server settings, executor provider/model, runtime graph, quantization, model
residency policy, public deployment or Git history was changed. Only the authorized classifier files
were downloaded. User session databases were not opened; verification used a dedicated temporary DB.

## Model compatibility findings

The [model card](https://huggingface.co/AmirMohseni/reasoning-router-0.6b) identifies a binary Qwen3
sequence classifier, Apache-2.0 metadata and `no_think`/`think` labels. The pinned config confirms
`Qwen3ForSequenceClassification`, IDs `0=no_think`, `1=think`, BF16 weights, 28 layers and 40,960
positions. Tokenizer limit is 131,072; that does not override the smaller architectural limit.
The card's inference uses raw prompt text, not a generative Qwen chat interaction.

The [author's methodology](https://huggingface.co/blog/AmirMohseni/reasoning-router) describes about
70k synthetic examples comparing Qwen3-8B thinking/non-thinking outputs. Closed-ended math uses
correctness, open-ended examples use reward comparisons; both correct favors no-thinking and both
wrong favors thinking. Multi-turn, code, multilingual and multimodal routing are excluded. Scores
are not a demonstrated calibration of correctness. Training-time maximum sequence length was not
established; it is distinct from the architecture's positional capacity.

[Author inference code](https://github.com/Amir-Mohseni/LLM-Router/blob/main/app/classifier.py) and
[Transformers classification documentation](https://huggingface.co/docs/transformers/tasks/sequence_classification)
were reviewed. Current APIs were checked through Context7. Built-in AutoTokenizer and
AutoModelForSequenceClassification require no repository code. The native forward/head differs from
a causal language model. [LM Studio documentation](https://lmstudio.ai/docs/developer) describes
supported generation/embedding interfaces; no supported endpoint for this safetensors sequence head
was established. We therefore used Transformers rather than assuming chat completion compatibility.

Optional dependencies: `torch>=2.6,<3`, `transformers>=4.56.1,<4.58`, `safetensors>=0.4,<1`.
Actual native verification: Python **3.13.12**, Torch **2.15.0**, Transformers **4.57.6**, Apple M5,
10 CPU cores, 16 GiB unified memory, macOS 26.3. Python 3.11.15 passed the deterministic framework
suite; a real Torch/model forward on Python 3.11 was not separately performed.

Pinned revision: `cf3084ab34a0984b03ea73d3dc46c8ecaf768b2b`.
Authorized safetensors: **1,191,592,464 bytes**; ten inference/card files total **1,207,479,226 bytes**.
No optimizer/scheduler/RNG/training pickle files were downloaded. CPU inference uses FP32, so weight
storage on disk is not an estimate of loaded process memory. See [inspection manifest](examples/classifier-router/inspection.json),
retained config, tokenizer config and model card in that directory. Weights remain in the HF cache.

## Architecture and lifecycle

```mermaid
flowchart TD
    A[Agent request] --> B{Explicit thinking override?}
    B -->|Yes| E[Existing executor loop]
    B -->|Adaptive| R[Router protocol / dispatcher]
    R --> C[ClassifierRouter: shared serialized worker]
    R --> G[Existing ReasoningRouter: model-only LiteLLM]
    C --> T[Normalized decision / scores / status]
    G --> T
    T --> P[Independent optional PlanCat]
    P --> E
    T --> E
    E --> V[Runtime events / SessionRecorder / Studio]
```

ClassifierRouter lazily loads one model per injected service. A single worker serializes forward
passes and idle model replacement; concurrent sessions receive independent normalized traces.
Same model/revision/device reuse weights. Context/threshold changes do not reload. Studio creates
one application service and lends it to fresh per-run agents through RouterDispatcher. Shutdown
cancels active tasks, then closes the shared worker. CLI agents can own their own router explicitly.
No global model registry or competing agent runtime was introduced.

Strict label/shape/score validation, configured context limits and requested classifier configuration
snapshots are generic. Classification timings use monotonic clocks and existing InferenceMetrics
measurements: request, queue, load, forward and token count. No generated reasoning or server timing
is inferred. Initialization includes lazy imports/loading/device setup; prediction includes preparation
and tokenization; forward includes transfer completion. Timings are not additive independent metrics.

Native argmax controls Adaptive; failure/timeout/invalid output requests ON. Explicit overrides win;
cancellation propagates without fallback/executor startup. Overall request and router deadlines
include queueing/loading. Synchronous native work already running cannot be forcibly stopped;
the async request ends, and a cancellation flag prevents post-load prediction. There are no retries.
PlanCat remains independent, disabled by default; its failure conservatively selects ON in Adaptive.

## Controlled routing comparison

Fixtures were saved before predictions. Twelve cases cover greetings, fact questions, translation,
summary, calculator use, missing facts, conflicting constraints, dependent workflow, correction,
reference to a prior result, ambiguity and multi-step arithmetic. Expected decisions are provisional
**developer judgments**, not human training labels or an empirical thinking-benefit oracle.

Each case was classified once in native latest-only and once in contextual mode, sequentially on CPU.
Two additional MPS forwards checked basic compatibility. Liquid saw the same ordered fixture messages
through its existing native-schema router, temperature 0, max output 32, timeout 30. Classifier uses
its own documented text/head preprocessing; these are not identical tokenized prompts across two
architectures. No executor or domain tool ran in this comparison. No failures were rerun until success.

Scores below are **thinking ON softmax scores**, not probabilities of correctness. Latencies include
each call's initialization/queue when applicable. No percentiles or large benchmark was performed.

| Case | Provisional expected | Latest label / ON score | Context label / ON score | CPU latest / context ms | Liquid decision / ms |
|---|---|---|---|---:|---:|
| greeting | OFF | no_think / .202 | no_think / .202 | 3115.3 / 51.2 | ON / 5051.4 |
| fact | OFF | no_think / .191 | no_think / .191 | 52.0 / 51.1 | ON / 162.6 |
| translation | OFF | no_think / .418 | no_think / .418 | 48.6 / 50.2 | ON / 144.6 |
| summary | OFF | no_think / .315 | no_think / .315 | 54.9 / 58.3 | ON / 148.7 |
| calculation | OFF | no_think / .452 | no_think / .452 | 52.8 / 55.9 | ON / 147.7 |
| missing | OFF | no_think / .265 | no_think / .265 | 48.4 / 49.3 | ON / 170.0 |
| constraints | ON | think / .608 | think / .608 | 132.7 / 131.7 | ON / 163.8 |
| dependent | ON | no_think / .425 | no_think / .425 | 103.5 / 104.0 | ON / 165.1 |
| correction | ON | think / .537 | think / .512 | 84.7 / 151.5 | ON / 225.3 |
| result follow-up | OFF | no_think / .459 | no_think / .377 | 51.4 / 86.0 | ON / 154.5 |
| ambiguous | OFF | no_think / .258 | no_think / .258 | 47.6 / 48.0 | ON / 144.0 |
| arithmetic | ON | think / .748 | think / .748 | 105.7 / 106.7 | ON / 161.5 |

Native classifier: 11/12 matches, 3 ON / 9 OFF; Liquid: 4/12 matches, 12 ON / 0 OFF.
Classifier missed one of four expected-ON cases. Both context formats yielded the same decisions,
not identical scores. The short correction fixture is different from the longer live correction.
The two examples do not establish general multi-turn accuracy.

Post-hoc threshold arithmetic on the retained contextual scores (no new inference): native None
matches 11/12; .6 matches 10/12 with 6 ON; .8 matches 5/12 with 11 ON. We did **not** adopt a
threshold. A conservative threshold may reduce false OFF while adding unnecessary thinking; it
requires task-success evaluation, not tuning on these twelve examples.

Raw inputs, exact prepared texts, scores, fingerprints, latencies and versions:
[routing cases](examples/classifier-router/routing-cases-v1.json),
[routing results](examples/classifier-router/routing-results-v1.json),
[threshold arithmetic](examples/classifier-router/threshold-analysis.json).

## Initialization, resources and device findings

- Standalone cold-import CPU probe: 10.945s initialization, .357s forward, 11.303s total;
  process RSS 39,567,360 → 2,119,729,152 bytes.
- Comparison script imports Torch/Transformers before timing: first CPU initialization 2.800s,
  first request 3.115s; RSS 278,413,312 → 2,141,093,888 bytes, then 2,162,458,624 after 24 calls.
  Initialization count **one** across all CPU requests and both context variants. This timing excludes
  imports already performed by the script; it must not replace the cold-process result.
- CPU warm comparison calls: about 48–152ms for this short input set. Live timings below differ.
- MPS supported on this host: greeting initialization 1.308s, forward .872s, total 2.182s;
  next fact forward/total about .258s. Both labels OFF. Two short observations do not establish an
  optimal device; CPU remained default and avoids deliberate GPU competition with Qwen.
- During the end-to-end campaign, one host snapshot showed ~21,982 MiB swap in use, out of
  ~23,552 MiB allocated. This is host-wide, with other applications present, not classifier-attributed
  memory or a before/after causal measurement. No processes/models were unloaded to improve results.
- Model-catalogue snapshots show Qwen loaded before and after every adaptive turn; classification itself
  does not issue an LM Studio load request. Prior Liquid comparison may have triggered normal JIT
  loading. No claim is made that retaining CPU weights cannot affect unified-memory pressure.
- GPU-specific memory, peak activation memory and attributable Qwen slowdown were not isolated.

## Actual NegoCat end-to-end smoke and controls

Eight sequential runs: four classifier-adaptive turns plus direct OFF and ON greeting/calculation
controls afterward. Correction continues the same successful complex conversation. Controls use
identical greeting/calculation user inputs and no prior history; model, prompts, tools, temperature 0,
4096 output budget, 180s model timeout and 300s execution cap are unchanged. No PlanCat call occurs.
The same shared CPU classifier is reused for all adaptive turns. Full recording uses a temporary DB.

| Turn | Native decision | Router wall s | Applied | Calls / tools | Total execution s |
|---|---|---:|---|---:|---:|
| Greeting | no_think (.798 winning score) | 10.738 | OFF | 1 / 0 | 36.823 |
| Savings $90 → $65 | no_think (.548) | .423 | OFF | 2 / 1 | 5.665 |
| Complex negotiation | think | .552 | ON | 3 / 5 | 77.837 |
| Corrected constraints | no_think | 5.876 | OFF | 3 / 5 | 43.597 |
| Direct greeting OFF | skipped | — | OFF | 1 / 0 | 2.601 |
| Direct savings OFF | skipped | — | OFF | 2 / 1 | 5.367 |
| Direct greeting ON | skipped | — | ON | 1 / 0 | 5.406 |
| Direct savings ON | skipped | — | ON | 2 / 1 | 10.478 |

Total wraps SessionService execution (including recording), not server inference alone. The first
adaptive greeting includes classifier startup and a slower first executor request; Qwen was already
reported loaded, so JIT loading is not established as its cause. The later controls are
warmer. No causal cold-start speedup claim is justified. Warm adaptive savings added about .298s
versus direct OFF while selecting the cheaper adequate mode; direct ON was slower with the same
correct $25/$300 result. Complex/correction were not each paired with both direct modes, so whether
thinking actually benefited those particular answers remains unproven.

Actual outputs/correlations are preserved, not rewritten:

- Greeting: appropriate conversational reply, no tools, reported executor reasoning tokens zero.
- Savings: `calculate_savings(current_bill=90, target_bill=65)` actually ran, returned monthly 25,
  annual 300; final agreed. Direct ON/OFF also agreed.
- Complex: original bill $120; A $70/$180 setup/24 months invalid; B $80/no setup/12 months eligible,
  $960/year; C $65/$300 setup/12 months eligible, $1,080/year. Selected B. Hypothetical $75 saves
  $45/month/$540/year, separated from confirmed offers. Five actual tools completed.
- Correction: latest budget $70 and C setup $120 retained in executor inputs/actual tool arguments;
  A contract invalid, B over budget, C eligible at $900/year. Hypothetical $75 exceeds budget.
  Numerical result correct, but closing negotiation language was too absolute (see Result above).
- Live correction classifier input was **1344 → 509 tokens**, dropping oldest complete messages;
  latest request was preserved. It returned OFF with ON score .432, unlike the shorter fixture's ON.
  Its 5.876s cost contrasts with short warm fixtures; context length and observed host pressure are
  plausible contributors, not experimentally separated causes. Executor received complete history.

[Smoke summaries](examples/classifier-router/smoke-v1/summary.json),
[sanitized actual outbound requests](examples/classifier-router/smoke-v1/requests.json),
[temporary database manifest](examples/classifier-router/smoke-v1/manifest.json), and individual JSON
files include recorded model inputs/outputs, tool IDs/results, executor metrics and full session data.
No candidate tools were generated/executed by classification; only the ordinary executor ran tools.

## Studio and persistence verification

Independent implementation/device/threshold/context controls were added to the existing settings.
Existing executor allowlists do not restrict classifier or planner selection. No credentials or cloud
inference are needed for local classification. Errors retain safe categories; no raw SDK exception is
transported. Classifier timings/scores use the existing router trace and InferenceMetrics. Requested
classifier options are retained for new traces; older records missing them remain readable.

Metadata recording strips prepared text; full recording redacts before storage; OFF persists nothing.
Live WebSocket projection never includes private prepared text. Historical restoration uses stored
traces without model calls. New optional JSON fields need **no database migration**. Existing Liquid,
PlanCat, Preference Lab, blind provenance, exports and sessions pass regressions.

Actual screenshots (ignored local artifacts):

- [Light historical classifier trace](screenshots/m482-classifier-trace-light.png)
- [Dark historical classifier trace](screenshots/m482-classifier-trace-dark.png)
- [Classifier controls](screenshots/m482-classifier-controls.png)
- [Dark settings](screenshots/m482-classifier-settings-dark.png)
- [Small viewport settings](screenshots/m482-classifier-settings-mobile.png)

Read-only screenshots restored the saved savings session through the real server. No message was
submitted during inspection. The live chat browser test separately exercised actual model/tool use.

## Automated verification and actual commands

Final results and captured command outputs are in
[verification logs](examples/classifier-router/verification-logs/).

| Verification | Actual result |
|---|---|
| YourMeow Python 3.13 | 300 passed, 1 skipped |
| YourMeow Python 3.11 | 300 passed, 1 skipped |
| Minimal base environment | 55 passed, 43 skipped |
| NegoCat `.venv` and `.venv-wheel` | 24 passed each |
| Frontend unit tests | 54 passed |
| Offline browser | 12 passed |
| Opt-in live chat/tools/context | Passed, 55.7s |
| Opt-in unreachable endpoint | Passed after test-selector/message assertions corrected |
| Other gated live inference/Qwen-only tests | 2 skipped; not claimed verified |
| Ruff lint/format, Prettier, frontend production build | Passed |
| YourMeow and NegoCat local builds | Passed |
| pip checks in framework/consumer environments | Passed |
| Neutral-directory installed wheel imports | Verified current classifier defaults and source bytes |

Two live test failures were preserved: first an ambiguous Base URL selector also matched planner
settings; after fixing that, the assertion expected older wording and missed the real actionable
capability-verification error. The final targeted check passed without changing application behavior
or retrying model generation. Initial integration test fixture failures similarly involved reusing a
closed agent; real Studio creates fresh agents borrowing the shared classifier, now covered directly.

Deterministic tests use fake loaders/tokenizers, not model downloads: label mapping, malformed scores,
thresholds, device errors, context overflow/truncation, initialization reuse, off-loop execution,
concurrent isolation, timeout/cancellation before/after loading, generic graph/tool loop integration,
explicit overrides, optional PlanCat, recording/redaction and historical transport. The native loader
is checked to request local safetensors with remote code disabled.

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
npm run format:check
npm run build
npm run test:e2e
# With a running temporary-database NegoCat Studio:
STUDIO_LIVE=1 STUDIO_LIVE_URL=http://127.0.0.1:8032 npx playwright test e2e/live.spec.ts

# NegoCat
.venv/bin/python -m pytest -q
.venv-wheel/bin/python -m pytest -q
.venv/bin/python -m build
```

## Reproduction, changed files and limits

[Installation/public API/manual testing guide](classifier-router.md) provides exact launch commands.
Independent routing evaluation, from YourMeow, writes a **new** directory:

```bash
.venv/bin/python -m examples.evaluate_classifier_router --output /private/tmp/router-comparison-new
```

End-to-end recording, from NegoCat (requires classifier dependencies and cached weights):

```bash
.venv/bin/python examples/verify_classifier_router.py --output /private/tmp/classifier-smoke-new
.venv/bin/python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
# http://127.0.0.1:8000
```

Core changes in YourMeow: `planning/classifier.py`, `planning/contracts.py`, planning models/exports,
Runtime router protocol annotation, optional classifier extra, inference metric-name extension,
Studio resource lifecycle/protocol/privacy handling, recorder private-field filtering, classifier
settings/trace components/types, focused backend/frontend/browser tests, offline fixture, evaluation
example, CI combination and this documentation. NegoCat: consumer router defaults/selection, shared
Studio dispatcher/resource, CLI override, classifier optional extra, consumer tests, smoke example
and README. Existing large uncommitted work from earlier milestones was preserved.

Remaining limits: uncalibrated scores, math-heavy single-turn training, one observed false-OFF,
context truncation/out-of-distribution role formatting, cold startup and unified-memory cost, native
forward cancellation limits, only two short MPS probes, native Python 3.11 forward unverified, no
selected complex ON/OFF quality control, no confidence calibration or statistical latency claims.
A live model may return incorrect advice regardless of routing. No router guarantees grounding.
Future research should collect paired **identical-state** executor outcomes before tuning a threshold
or learning a policy. M5 will need bounded startup/resource budgets and cancellation/backpressure
measurements; this milestone does not implement voice or inference optimizations.

### Source-file inventory for this increment

YourMeow (paths relative to repository root; prior unrelated work is separately visible in the saved
Git inventory):

```text
.github/workflows/ci.yml
pyproject.toml
README.md
yourmeow/planning/__init__.py
yourmeow/planning/models.py
yourmeow/planning/contracts.py                 added
yourmeow/planning/classifier.py                added
yourmeow/runtime/graph.py
yourmeow/inference/models.py
yourmeow/studio/protocol.py
yourmeow/studio/server.py
yourmeow/sessions/recorder.py
apps/studio/src/types.ts
apps/studio/src/components/Settings.tsx
apps/studio/src/components/Trace.tsx
apps/studio/src/components/classifier.tsx       added
apps/studio/src/components/classifier.test.tsx added
apps/studio/e2e/classifier.spec.ts              added
apps/studio/e2e/live.spec.ts
tests/test_classifier_router.py                added
tests/test_reasoning_router_studio.py
tests/fixtures/studio_host.py
examples/evaluate_classifier_router.py         added
docs/classifier-router.md                      added
docs/classifier-router-verification.md         added
docs/examples/classifier-router/               new evidence and logs
docs/architecture.md
docs/reasoning-router.md
docs/engineering-lessons.md
docs/screenshots/m482-*.png                     new ignored local artifacts
```

NegoCat:

```text
pyproject.toml
README.md
negocat/agent.py
examples/studio.py
examples/chat.py
examples/verify_classifier_router.py           added
examples/verify_reasoning_router.py            pin historical generative procedure explicitly
tests/test_agent.py
```

CI adds an optional classifier/runtime combination and explicitly installs CPU-only Torch for that
combination rather than needlessly fetching CUDA wheels. Remote CI itself was not run. Existing
large uncommitted changes and experiment directories remain unstaged; nothing was committed or
pushed. Full current Git inventories are retained in verification-logs. The temporary Studio on 8032
was stopped after verification; LM Studio on 1234 remained available.

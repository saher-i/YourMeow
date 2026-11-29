# Negotiator long-dialogue profiling and provisional timeout recommendation

## Outcome

Three independent synthetic streaming negotiations were attempted. **All three hit the 300-second
turn deadline on the fifth representative message**, after the above-budget/no-fee offer had been
recorded correctly. There were **15 executed turns: 12 completed, 3 limit-exceeded**, and
**27 model invocations: 21 completed, 3 budget-exhausted, 3 interrupted by the overall deadline**.
The planned sixth/final-offer turns were not attempted: the harness stops a scenario on failure.
No customer approval was fabricated and no simulation is reported as successfully completed.

| Scenario | Turns executed/planned | Sum of client turn durations | Last outcome |
|---|---:|---:|---|
| user_style_90 | 5/6 | 420.94s | limit_exceeded on turn 5 |
| higher_bill_110 | 5/6 | 405.85s | limit_exceeded on turn 5 |
| corrected_terms_100 | 5/6 | 410.92s | limit_exceeded on turn 5 |

These are three variants of the same negotiation pattern, not independent evidence of broad
agent reliability. The fixed fixtures and expected arithmetic were saved before inference.

## Reproducible setup

- Executor: `lmstudio-community/Qwen3.5-9B-MLX-4bit` via MLX Serve, localhost port 11234.
- Temperature 0; output budget 4096; requested backend timeout 180s; runtime deadline 300s.
- Adaptive policy, PlanCat disabled, no secondary router. Arch-Router on port 1234 was unavailable
  in every turn, so executor thinking was ON throughout. This does not test successful routing.
- One existing same-settings empty-budget retry per user turn; no manual retries or hidden corrections.
- Streaming enabled, full recording, temporary SQLite DB, synthetic briefs only.
- Existing `ProfilingBackend(memory=True)` and `SessionRecorder` were reused. No new profiler,
  runtime, server settings, prompts, tools, token budgets or timeouts were introduced for this study.
- Model initially reported loaded. No model download, unload or inference-server restart occurred.
- No cold-start experiment or excluded warmup. Memory sampling/recording overhead was not isolated.

Briefs used current/target/maximum monthly prices of 90/60/70, 110/70/80, and 100/65/75.
Each had a 12-month maximum and zero permitted upfront fees. The scripts included a greeting,
24-month offer, hold message, monthly-price/activation-fee trade-off, above-budget fee waiver,
and a planned eligible final offer. Ground truth is in fixtures.json, not inserted as expected answers.

## Model-call timings and timeout comparison

The **21 completed model calls took 7.38–32.48 seconds**. Three failed calls consumed all 4096
output tokens as provider-reported reasoning, without usable final content. Their durations were
166.96s, 166.41s, 165.69s.
Each triggered the configured same-settings retry. None of the three retries finished before the
original turn deadline; their partial token totals are unavailable, not zero.

| Candidate per-call limit | Completed calls it would have interrupted | All measured calls beyond limit |
|---|---:|---:|
| 30s | 2/21 | 8 |
| 45s | 0/21 | 6 |
| 60s | 0/21 | 6 |
| 90s | 0/21 | 6 |
| 120s | 0/21 | 3 |
| 180s | 0/21 | 0 |

This table is a counterfactual comparison of recorded durations. We did **not** implement these
limits or rerun the requests under them. Cancellation, queuing and retry behavior can change actual
results, so it is not a measured speedup or proof that retries would recover.
“Completed” here means normalized invocation completion, not a correctness judgment.

### Recommendation for now

Investigate **60 seconds as an explicit total wall-clock deadline per model invocation**, with
**at most one shared retry per turn**, retaining the exact thinking mode, messages and settings.
Keep the overall deadline at 300 seconds initially. A retry must fit remaining time, count against
model-call limits, close the client stream, and never rerun completed tools. User cancellation must
stop rather than trigger a retry. Server-side termination remains best-effort until independently verified.

Why 60: it retains all 21 completed calls in this sample, allows margin above the observed 32.48s
maximum, and interrupts the three observed budget-exhaustion paths much earlier. Thirty seconds
would have interrupted two completed calls. Forty-five seconds also retains all observed completed
calls but offers less headroom for workload and machine variation. Ninety seconds is more permissive
but spent longer waiting in these unproductive cases. This is a provisional engineering choice,
not an optimized or statistically established threshold.

**No timeout policy was changed.** A transport/read timeout alone should not be assumed to bound
an entire streaming generation; the proposed hard deadline must surround the whole model invocation.
The observed same-settings retry recovery rate is **0/3**, with the retry deadline-censored in each
case. That does not prove a longer retry could never finish, but provides no evidence of benefit here.
A timeout protects waiting time; it does not repair grounding or guarantee a response.

## Metrics and resource observations

- First observable generated-token timing: **2.89–5.68s**, available for 24/27 invocations.
- First normalized visible-text timing: **6.81–32.47s**, available for 16/27 invocations.
  This may include provisional text accompanying tool requests; it is not necessarily the final
  representative-facing answer. Failed long turns had no final_response event.
- Provider-reported usage available for 24/27 calls: **85,954 input tokens, 20,669 output tokens,
  18,903 reasoning tokens**. Totals exclude unreported partial work in the three interrupted retries.
- Sampled minimum system-available memory across retained measurements: **1,339,506,688 bytes**
  (about 1.25 GiB). Reported swap snapshots ranged **5,239,144,448–5,479,006,208 bytes**.
  These are system observations, not proof that memory pressure caused the generation failures.
- Client RSS and sampled client peaks are retained per invocation. They are not inference-server
  RSS or GPU allocations. Separate GPU/unified-memory allocation, queueing, prefill and decode
  breakdowns are unavailable unless explicitly present in the raw provider metrics.
- Nine domain tool executions completed successfully. No malformed source/offer identifier,
  argument-validation failure, or duplicate side effect caused the long waits.

All timing durations use existing monotonic-clock measurements. Metric provenance is retained in
invocations.jsonl (client_measured, provider_reported or sampled values). Missing values remain absent.

## Quality observations kept separate from runtime completion

Manual inspection, not an LLM judge:

1. In the first completed counteroffer response the model invented being an Xfinity customer
   “for a while,” despite no supplied tenure. Existing prompt restrictions did not prevent it.
2. In the $110-bill scenario it called the $95 offer “$25 more than what I'm paying now.”
   The $25 difference was from the $70 target; this confuses current price with target.
3. Provisional text on the fee-waived offers called them “better,” without distinguishing lower
   upfront cost from higher twelve-month total. The example totals are $860→$864, $990→$996,
   and $915→$936. Both old and new offers violated different hard constraints.
4. Hold messages correctly used one model call and no tools, but still took 19.04s, 10.61s,
   and 7.42s under thinking ON. Adaptive routing benefits cannot be measured with its server absent.

Tool eligibility checks correctly rejected the constraint violations, and offer/source references
resolved without the earlier UUID copying failures. These do not make the generated speech correct.
No outputs were silently rewritten and no prompt changes were made mid-study.

## Artifacts and exact commands

All evidence: [artifact directory](examples/negotiator-timeouts/v1/).

- fixtures.json: exact cases, briefs and predefined expectations.
- results.json / turns.jsonl: actual utterances, per-turn events, outcomes and latency.
- *-session.json: full recorded inputs, normalized outputs, configurations, tools and runtime events.
- profile-summary.json / invocations.jsonl: per-invocation metrics and timeout comparisons.
- environment.json: observed platform and initial model catalog metadata.
- sessions.sqlite3: retained backup of the dedicated verification DB; original path in manifest.json.

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/verify_negotiation_sources.py \
  --fixtures examples/fixtures/negotiation-timeouts-v1.json \
  --stream --memory --output /tmp/negocat-timeout-profile-new
python examples/summarize_negotiation_timeouts.py /tmp/negocat-timeout-profile-new
python -m pytest -q
```

The output directory must be new. A comparable run may take around twenty minutes with the current
failure behavior. No actual UI/browser test was performed; these were programmatic streaming
simulations using the same runtime, recording and profiling boundaries.

Verification: **54 NegoCat tests passed**, including fixed-fixture ground truth checks; Ruff passed.
Production runtime and frontend code were unchanged. No new package dependencies or installs were
needed for the diagnostics; no commits, pushes or publication occurred.

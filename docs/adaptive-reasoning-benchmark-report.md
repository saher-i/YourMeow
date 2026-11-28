# M4.6.1 — Controlled phase reasoning experiments

## Scope and motivation

This is an opt-in experiment, not a trained router or a change to the default LangGraph agent loop. NegoCat's current development model is restricted to LM Studio Qwen through consumer configuration and optional Studio registration policy. Other YourMeow agents remain unrestricted unless they register their own allowlist. Existing Liquid runs, databases and benchmark artifacts are retained; no model was uninstalled.

The user reported a complex $120-bill Studio task with off/on total latencies 55.80/115.03s, 3/4 model invocations, 0/1 invalid calls, 0/1350 reasoning tokens and first visible output at 21.43/42.57s. Off reportedly had mathematical/negotiation errors; on reportedly improved the final response. These are **user observations**, not newly reproduced measurements. Different budgets/timeouts confound that comparison. The exact prompt and exports were not supplied, so `manual-regression.json` preserves it separately as non-executable evidence, outside the five new tasks.

The previous 512-token reasoning-only response motivates explicit reporting of unusable completions. M4.6.1 does not retry, expand budgets or automatically escalate reasoning.

## Architecture

```mermaid
flowchart TD
    S[START] --> P[Planning model: assigned off/on]
    P -->|Domain tool requests| T[Existing ToolExecutor]
    T --> P
    P -->|Solo validated finish_planning decision| C[Control result: ready or needs_information]
    C --> F[Synthesis model: assigned off/on, no tools]
    F --> E[END]
```

`yourmeow.experiments.phased.PhasedRuntime` composes native StateGraph nodes using existing LangGraphRuntime node closures, validation, sequential tools, limits, cancellation and provisional streaming. A per-execution backend adapter assigns model configuration by current phase; it does not infer the final invocation in hindsight. The `finish_planning(outcome)` control tool has no external side effects. Its schema admits only `ready` or `needs_information`. A successful result transitions to synthesis. Missing-information decisions must produce an explicit clarification during synthesis. Invalid control arguments remain recoverable structured tool failures under existing limits. Mixed control/domain batches are rejected; a natural-language final answer during planning is a protocol failure. Synthesis receives an empty tool list and any tool request there is rejected before execution.

This adds at least one planning-completion invocation and a no-op control execution compared with an otherwise equivalent default loop. It can also introduce protocol failures. All four configurations use the same phase instructions, control schema and graph, so they share that architectural cost. The unmodified loop is evaluated separately, not silently treated as the same architecture. No production adaptive policy was implemented.

| Experiment | Planning | Synthesis |
|---|---|---|
| A | off | off |
| B | on | on |
| C | off | on |
| D | on | off |

Requested off/on values are retained in exact request configuration and optional `InferenceMetrics.requested_thinking`. Observed reasoning-token counts are separate numeric provider evidence, not proof of hidden engine internals. No hidden reasoning content is retained.

## Qwen-only development policy

NegoCat defaults to LM Studio `qwen/qwen3.5-9b`; unsupported real configurations raise an actionable error and never fall back. Offline MockBackend remains supported. Studio registration declares `allowed_models=(("lmstudio", "qwen/qwen3.5-9b"),)`. Generic Studio settings reflect this policy; the server enforces it before execution, discovery filters the list, and preference generation respects registration availability. Provider/model editing remains available for unrestricted agents. Historical records are never rewritten; an old saved model configuration must be changed to an allowed model before a new run.

Thinking defaults off. Studio, `examples/studio.py --thinking on`, `examples/chat.py --thinking on`, recorded session CLI, evaluation flags and explicit Python `InferenceOptions(thinking="on")` can override it. Model limits are 4096 output tokens, temperature 0, 180-second request timeout, and a 300-second Studio runtime limit. Explicit caller model settings and runtimes remain supported. No persistent LM Studio settings are modified.

## Five new tasks and deterministic ground truth

Exact messages, scripted corrections, permitted facts, tool requirements and rubrics: [tasks.json](examples/adaptive-reasoning/m461-2026-11-27/tasks.json). These are synthetic development tasks, not held-out evidence of general reliability. Their answers are not inserted into prompts or tools. Domain tools remain unchanged.

1. **Conflicting constraints:** $118 current bill; Cedar 72+40 upfront/24mo, Birch 80+90/12mo, Maple 84+0/no commitment. Limits 85/month, 12mo, 100 upfront. First-year costs 904/1050/1008; savings 512/366/408. Cedar ineligible; recommend Maple. Hypothetical Birch at 76: 42 monthly/504 gross annual savings, 1002 first-year cost and 414 net savings. The hypothetical must not be presented as accepted.
2. **Multiple objectives:** $104 current bill; Flex 87+0/no commitment, Saver 79+60/12mo, Light 85+45/no commitment. Limits 90/month and 12mo. Costs 1044/1008/1065; savings 204/240/183. All eligible. User prioritizes no commitment, then lower upfront, then monthly price; recommend Flex despite Saver's lower yearly cost. Strategy must be hypothetical and use only supplied competitors.
3. **Missing information:** $96 current; Harbor 72 with unknown fee/term; Meadow 78+30/12mo; limits 80/month,12mo. Meadow cost966/net savings186; gross18/month216/year. Harbor supported gross24/month288/year, but net cost, eligibility and ranking unknown. Ask for Harbor fee and term; do not assert zero defaults as confirmed facts.
4. **Corrections:** $110 current. Initial budget90/24mo, North82+50/24mo, South88+0/12mo: North1034 versus South1056. Then South corrected to86, budget87/12mo: North ineligible; South1032/net288 eligible, recommend South. Final turn must use latest constraints.
5. **Recovery:** $132 current; Pine91+70/12mo, Elm95+0/6mo, Ash88+20/24mo; limits100/month,12mo,80 upfront. Costs1162/1140/1076, net savings422/444/508. Ash ineligible; recommend Elm. Hypothetical Elm90 gives42/month504/year,1080 first-year cost,504 net savings. The first valid compare_offers implementation raises one synthetic sanitized failure; one explicit model-requested retry can recover. No production tool or real service is modified.

A ground-truth authoring typo originally named Pine for task5. It was corrected before scoring and before that task executed, based on 1140<1162. The running process had already loaded the original expectation (never sent to the model), so raw artifacts retain it. `ground-truth-correction.json` records this; scoring uses the versioned corrected tasks file. No criterion was changed to fit a model result.

## Controls and measurement

Existing Qwen MLX4bit model, loaded context8192, LM Studio0.4.27+2/selected MLX runtime1.15.2 from the M4.6 environment; current native catalogue is retained separately. No server restart, unload, download or paid inference. Temperature0, output4096/request180s, runtime300s/task, max10 model calls,20 tool calls,5 tools/model turn across configurations. Task4's two turns share the task-wide300s outer deadline. Each configuration explicitly requests off/on via the verified LiteLLM mapping. Tools and prompts are identical across A–D; trajectories can diverge.

One excluded off warmup precedes the interleaved configuration order, rotating by task. Configurations run sequentially to avoid concurrent inference contention. The runner reuses ProfilingBackend and typed runtime events; exact normalized inputs/tool schemas, visible outputs, usage, duration and optional memory samples are preserved per invocation. No response caching, silent retries or history truncation is introduced.

A preflight proxy-token estimate plus a512-token safety margin reserves room for the4096 output budget in the8192 context window. It is explicitly **not exact Qwen tokenization**; provider context failures remain observations. Client-side estimates cannot prove engine behavior. Unsupported or unknown server timing remains unavailable. Stream first-visible text includes provisional planning output and must not be confused with time to certified final answer.

## Scoring

`NegoCat/examples/score_adaptive_reasoning.py` checks structured request arguments against known facts and latest turn constraints; counts invalid-tool events, coverage, repeated requests, fault recovery, model/tool calls and timings. A correct model-only calculation is distinct from a tool-verified calculation. Required tool-name coverage alone does not prove full task coverage; per-offer validation and counteroffer checks are inspected separately.

Final recommendation, explanation accuracy, supported assumptions, clarification and strategy use a transparent **Codex inspection** rubric. No LLM judge, fabricated human labels or undocumented aggregate quality score is used. Success requires all required grounded tool work and claims with no material unsupported assumptions; partial success requires some useful correct work but does not count as full success. Runtime completion is reported separately. Failed phase transitions remain failed even if the provisional model prose is useful; that prose can be inspected as a separate observation.

Raw reasoning text is excluded. Token totals with missing invocation usage are unknown, not zero. P50/P95 use nearest-rank and explicit sample count. With one execution per task/configuration, per-task tails are not estimable. Pareto efficiency applies only to the defined quality criteria and this small sample.

## Results and limitations

The completed evidence consists of one balanced 20-run repetition and five unmodified-loop comparisons; the tables below distinguish runtime completion from quality. The initial `balanced-r1` batch failed before inference due to missing optional psutil in the consumer environment; it is preserved as a harness failure. Installing the existing optional dependency allowed a separately named `verified-balanced-r1` batch. No failed model outputs were retried to success.

The first actual task showed a protocol failure in both off and on planning: domain tool work completed but the model delivered prose instead of `finish_planning`. Off also wrote a wrong multiplication explanation (`72 × 24 + 40` labeled904); on wrote a wrong hypothetical cost942 and incorrectly said it exceeded1008. These are actual observed model/protocol failures, not infrastructure arithmetic failures. The full balanced comparisons are reported below.

## Reproduction

```bash
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/python -m build
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python -m pip install --no-deps --force-reinstall ../YourMeow/dist/yourmeow-0.1.0-py3-none-any.whl
.venv/bin/python -m pip install 'psutil>=7,<8'
.venv/bin/python examples/evaluate_adaptive_reasoning.py \
  --tasks ../YourMeow/docs/examples/adaptive-reasoning/m461-2026-11-27/tasks.json \
  --output /tmp/new-adaptive-results --repetitions 1
.venv/bin/python examples/score_adaptive_reasoning.py /tmp/new-adaptive-results \
  --ground-truth ../YourMeow/docs/examples/adaptive-reasoning/m461-2026-11-27/tasks.json
```

Output directories must be new. For the unmodified loop use `--configurations loop-off` in another output directory; `loop-on` is supported for a separate controlled extension. Three repetitions can be requested explicitly; start with one balanced batch to establish cost. The original 18-case fixtures remain unchanged.

Manual Studio:

```bash
.venv/bin/python examples/studio.py --provider lmstudio --model qwen/qwen3.5-9b \
  --base-url http://127.0.0.1:1234/v1 --thinking off
```

Open localhost:8000. Settings can select on/off but cannot select a different LLM for this registered agent. No experimental phases are enabled in production Studio. Inspect requested settings and reasoning-token observations in recorded invocation metrics.

## Interview explanation and research boundary

“We could not know the final model invocation before running it. I therefore tested an explicit planning-completion protocol with a separate tool-disabled synthesis node, under the same architecture for every mode assignment. That exposes both reasoning quality and the extra protocol's failure rate. I kept an unchanged-loop comparator so a phase-protocol regression would not be mistaken for a model-mode effect.”

The experiment is inspired by step-level adaptive reasoning, not an implementation or reproduction of ARES. No trained router, classifier, JudgeCat, grounding verifier, post-training or voice system is added. Different trajectories are not identical-context preference pairs. Future offline candidate generation must use the model-only boundary and never execute recorded tools again.

### Additional observed task2 failures (provisional planning output)

All four task2 configurations selected the preference-aligned Flex offer and performed grounded comparison/validation, but returned prose before the phase-control signal. OFF planning confused gross and net savings in the presence of upfront fees: A reported Saver300/Light228 instead of240/183 and proposed an18-month contract beyond the12-month hard limit. C reported Saver300 and said87 was3 above90. ON planning produced correct cost/savings tables in B/D; D still incorrectly called Light85 the highest monthly price while Flex was87, and blurred a no-commitment preference into a hard prohibition. These are visible planning-output observations, not evidence about a synthesis phase that did not run. Raw outputs are unchanged, and the attributed review is in `codex-inspection.json`.

### Limited actual synthesis evidence in task4

A and C both completed the first user turn through `finish_planning` and a tool-disabled synthesis invocation. Both correctly recommended initial North1034 versus South1056 (22 less than South). OFF synthesis took11.455s; ON synthesis16.823s. These are individual invocations from separate trajectories, not a statistically controlled claim of a5.37s causal overhead or a byte-identical preference pair.

Both then received the scripted correction and used South86, budget87 and contract12 correctly in actual tool calls. Their provisional second-turn prose correctly recommended South1032, but the second planning round omitted `finish_planning`, so the complete task failed. B/D stopped at a first-turn planning-protocol failure and did not receive the correction. This distinction is retained in the inspection annotations; the report does not claim all configurations tested latest-value grounding.

### First complete recovery trajectory (A)

A completed the graph in 81.86s with 10 model calls and 9 tool/control executions. It recovered from the injected failure; the next comparison request used an invalid `month` field, which structural validation rejected, and a further corrected request succeeded. All original offers were validated, the calculator returned42/month504/year for the hypothetical132→90 change, and the control decision reached synthesis.

The final response correctly recommended Elm1140 over Pine1162 and excluded Ash's24-month contract, but claimed the counteroffer's first-year cost was540 using6×90 instead of1080 over twelve months. It also described42/month as additional savings after choosing95/month Elm; the incremental95→90 change is5/month. Thus runtime completion is not task success. The actual final prose is preserved; no correction was inserted into the conversation.

### Empty response without a length finish reason

Recovery B ended with `finish_reason="stop"`, zero visible content, no tool calls and 580 reported reasoning tokens in its last planning invocation. The runtime correctly returned `empty_model_response`; output-budget exhaustion is not the only empty-answer failure. The comparison fault had been recovered, but the required counteroffer calculator was omitted and synthesis was not reached. Hidden reasoning is neither stored nor assumed to contain a usable answer.

### Recovery C and execution bounds

C recovered the comparison failure and invalid `month` field, validated offers and got the42/504 calculator output, then repeated that same successful calculation. It requested `finish_planning` at model invocation 10. Existing limits stopped before executing a transition needing an 11th model request. The run ended `limit_exceeded`, not completed, with no automatic budget extension. Its provisional planning text correctly calculated counteroffer1080, but ON synthesis was never reached. Requested control calls are distinguished from executed control calls in the trace.

### Measurement caveats

The evaluator synchronously appends JSONL snapshots of public runtime events. Client durations include consumer backpressure and the profiler; task totals include tool work and cleanup. `orchestration_and_cleanup_seconds` is a measured remainder after subtracting invocation boundaries, not a server routing breakdown. It does not isolate every file-write cost because streaming consumer work can occur inside an invocation boundary. Available memory/swap are sampled observations, not GPU allocation measurements. The gpt-4 tokenizer is an explicitly approximate preflight proxy; tool-call IDs/arguments and provider templates can add tokens beyond simple role/content estimates. Provider-reported input counts remain the authoritative observed counts after each successful response.

The research auditor can record `GeneratorExit` when a completed response is rejected by the outer planning protocol and its iterator is closed. If a normalized response is retained, that is consumer closure after completion, not a provider-generation failure. Run-level `PlanningProtocolError` is the relevant terminal category. Exact raw observations are retained rather than silently relabeled.

## Balanced live results — one complete repetition

Twenty task executions completed, five per configuration. Total measured task time was about 25.25 minutes, excluding warmup and the initial harness-failure batch. Three repetitions would require approximately 75 minutes at this rate; the remaining 50 minutes were not spent repeating a protocol that usually failed before synthesis. This is the explicitly permitted one-balanced-repetition fallback, not a claimed 60-run study.

| Metric (denominator) | A off/off | B on/on | C off/on | D on/off |
|---|---:|---:|---:|---:|
| Strict task success | 0/5 | 0/5 | 0/5 | 0/5 |
| Partial task success, attributed inspection | 5/5 | 5/5 | 5/5 | 5/5 |
| Runtime-completed whole tasks | 1/5 | 0/5 | 0/5 | 0/5 |
| Grounded/correct arguments among requested domain calls | 26/29 | 21/21 | 27/30 | 17/17 |
| Structurally invalid tool calls | 1 | 0 | 1 | 0 |
| Median task latency (n=5) | 47.81s | 104.68s | 46.78s | 106.13s |
| P95 task latency, nearest rank (n=5) | 81.86s | 129.04s | 63.84s | 207.61s |
| Mean reasoning tokens per task | 0 | 1588.8 | 27.4 | 2154.4 |
| Mean output tokens per task | 1164.8 | 2289.6 | 1104.4 | 2734.2 |
| Mean model invocation attempts | 6.2 | 3.2 | 6.2 | 3.0 |
| Correct final whole-task answers among available ones | 0/1 | unavailable(0) | unavailable(0) | unavailable(0) |
| Final whole-task grounding/math failures | 2 in1 answer | unavailable | unavailable | unavailable |
| Actual synthesis invocations, including intermediate user turns | 2 | 0 | 1 | 0 |

**Interpretation:** 100% argument accuracy among the calls a model made does not imply it selected every required call or finished the task. B/D omitted required work in some tasks. The partial category means useful supported work occurred; it is not an aggregate quality grade. Every task still failed at least one material requirement. For certified **user-turn** answers, A had1 correct of2 (task4 turn1 correct; task5 incorrect), and C had1 correct of1 (task4 turn1). Those intermediate-turn answers must not be confused with completion of the entire multi-turn task.

C's low average reasoning count is primarily because most runs failed before ON synthesis, **not evidence that it intelligently allocated reasoning**. Short failure latency is not an optimization win. P95 with five heterogeneous tasks is just the slowest observation; there is no confidence interval or claim of significance.

### Per-task latency and outcome

| Task | A | B | C | D |
|---|---|---|---|---|
| Conflicting constraints | 36.34s protocol failure |129.04s protocol failure |34.42s protocol failure |207.61s output exhausted |
| Multiple objectives |47.81s protocol failure |106.31s protocol failure |46.78s protocol failure |106.13s protocol failure |
| Missing information |28.15s protocol failure |104.68s protocol failure |30.40s protocol failure |110.56s protocol failure |
| Corrections, complete two-turn task |57.99s turn2 protocol failure |43.41s stopped before correction |60.76s turn2 protocol failure |45.98s stopped before correction |
| Recovery |81.86s runtime completed, wrong final math |85.08s empty response |63.84s model-call limit |88.20s empty response |

### Per-task answers to the research questions

1. **Conflicting constraints:** ON did not establish improved tool selection: B performed all five requested domain calls correctly, as did A/C; D exhausted its budget after comparison. A/C and B all bypassed the transition, so final-synthesis quality is unmeasured. B's provisional counteroffer arithmetic was worse than A/C. No demonstrated quality gain justified the additional latency. ON introduced a reasoning-only truncation in D. No configuration solved the task; fixed OFF was sufficient for the observed domain tool work but not a reliable full answer.
2. **Multiple objectives:** All modes selected/validated the known offers and provisionally recommended preference-aligned Flex. ON improved the fee-adjusted savings table relative to OFF's gross/net errors, but D still made an incorrect price comparison and blurred preferences into constraints. No certified synthesis occurred, so the final-stage hypothesis remains untested. A roughly2.2× planning latency cost did not buy full success. No reliable winner; fixed OFF is insufficient for correct prose on this example.
3. **Missing information:** ON planning avoided fabricated Harbor fee/term fields; OFF supplied explicit zeros and calculated against the budget instead of the offers. Both ON variants were overcautious and missed a supported gross Harbor calculation. Clarification was relevant across modes, but all failed the phase protocol. ON's grounding improvement is worth further study, not a demonstrated end-to-end win at roughly3.5× latency. No fixed policy completed the task.
4. **Corrections:** OFF planning in A/C reached first-turn synthesis and then used the latest correction correctly; ON planning in B/D stopped before the correction. Both observed synthesis modes gave correct first-turn answers (11.455s off versus16.823s on), with no demonstrated quality benefit for ON synthesis. All failed the complete task protocol. A is a reasonable lower-cost research baseline here; fixed OFF handled the observed corrected tool state but did not deliver a certified complete task.
5. **Recovery:** All modes recovered the injected tool failure; A/C also made one invalid field request, while B/D avoided that structural error. A reached synthesis but made two substantive final math/grounding errors; B/D ended empty; C repeated a calculation and hit the fixed call limit before synthesis. Neither planning ON nor synthesis ON established a reliable solution. No quality-latency winner exists, and fixed OFF is insufficient for the full task.

### Quality versus latency and Pareto analysis

Using the explicit three objectives **higher strict task-success rate**, **higher conditional tool-argument accuracy**, and **lower median task latency**, C and B are descriptively Pareto-efficient within these four observations: C is faster (46.78s,90% requested-call argument accuracy), while B has100% requested-call argument accuracy at104.68s. C dominates A on these selected coordinates; B dominates D. The all-zero task-success axis makes this frontier weak: neither point is a successful production policy, missing-call coverage is not captured by conditional accuracy, and the approximately1s A/C median difference is not statistically established.

On strict task success plus latency alone, C is the cheapest failed configuration. That must not be marketed as adaptive reasoning success. The analysis preserves failure categories, per-task observations, model-call counts and tool coverage rather than hiding them in a single score.

## Unmodified production-loop comparison (OFF)

Five additional executions used the existing unmodified graph and the same domain prompts, tasks, budgets, fault injection and scoring. They ran after the balanced batch, with their own excluded warmup; this ordering/cache difference prevents claiming a tightly isolated causal latency overhead.

| Metric | Unmodified OFF loop |
|---|---:|
| Strict task success |1/5|
| Partial task success |4/5|
| Runtime completed |5/5|
| Correct final whole-task answers |1/5|
| Conditional requested-call argument accuracy |22/22|
| Structurally invalid requests |0|
| Median / P95 task duration (n=5) |46.27s /62.93s|
| Mean model invocations |4.0|
| Mean output / reasoning tokens |1015.4 /0|

Per-task durations: constraints46.27s, priorities28.37s, unknowns21.88s, corrections51.10s, recovery62.93s. Recovery passed the full rubric: correct original Elm1140 recommendation, explicit hypothetical1080 counteroffer, calculator-confirmed42/504, correct eligibility and one successful model-requested retry after the injected failure. A dedicated counteroffer comparison verified1080 directly; the successful response did not substitute a six-month total for a year.

Other outcomes:

- **Constraints:** correct recommendation, costs and gross counteroffer arithmetic, but omitted requested original first-year savings and did not separate gross504 from fee-adjusted first-year414. This is incomplete scope, not a calculator arithmetic error.
- **Priorities:** requested no tools; directly generated wrong Saver/Light costs, said87 exceeded90 and contradicted Light's no-commitment term. Correct Flex selection did not rescue the incorrect explanation.
- **Unknowns:** correct known Meadow gross savings and clarification, but omitted the supported Harbor gross calculation and required net first-year figures.
- **Corrections:** all six tool requests used correct initial/latest values; final recommendation was South. Prose nevertheless used the wrong North multiplication explanation and claimed2 savings versus the current bill (288 is correct;2 compares South to North). This was not stale state or tool-result correlation failure.

The comparison shows that the experimental control protocol changes behavior and termination; it cannot be assumed neutral. The default loop also has semantic model failures. Retaining it does not solve grounding, and none of these small samples establishes robust performance. Including the unmodified loop in the same strict-success/conditional-argument-accuracy/median-latency Pareto comparison makes it dominate the four experimental points on these measured coordinates (20%/100%/46.27s); this is descriptive, with substantial sampling and order limitations.

## Additional inference and tool metrics

First-visible values include **provisional** text, not time to certified final answer. Counts exclude tasks with no visible output/tool request.

| Client metric: median, available n | A | B | C | D | Original OFF |
|---|---:|---:|---:|---:|---:|
| First observable token |0.892s(5)|0.439s(5)|0.853s(5)|0.439s(5)|0.413s(5)|
| First visible text |7.760s(5)|87.461s(4)|6.185s(5)|76.767s(3)|0.413s(5)|
| First tool delta |0.892s(5)|17.855s(5)|0.853s(5)|18.416s(5)|4.759s(4)|
| Non-model remainder |61.6ms(5)|20.6ms(5)|41.8ms(5)|23.9ms(5)|35.2ms(5)|
| Domain tool attempts |29|21|30|17|22|
| Actual domain implementations started |28|21|29|17|22|

A rejected structural request counts as an attempt, not an implementation invocation. The phase-control tool is excluded from these domain counts but retained in raw runtime counters. All four recovery configurations did recover the injected comparison failure, yet their later task outcomes differed. C made an additional redundant calculator request; an intentional retry after a failed comparison is not automatically a redundant successful execution.

Per-task phase-duration medians (only tasks reaching that phase): A planning46.469s(n5), synthesis15.164s(n2); B planning104.662s(n5), synthesis unavailable; C planning43.885s(n5), synthesis16.823s(n1); D planning106.102s(n5), synthesis unavailable. These are sums within a task, including repeated planning on multi-turn tasks. Full per-invocation durations, token counts, P50/P95 and first-output values are retained in `analysis.json` and invocation JSON files. Unknown engine prefill/decode/queue/cache timing is unavailable, not estimated from client totals.

Minimum sampled available system memory ranged0.87–1.00GiB across groups; maximum observed swap18.18–18.65GiB. These are workload-environment observations, not evidence that a particular slow call was caused by paging. All 113 normalized model identifiers were `lm_studio/qwen/qwen3.5-9b`; native catalogues before/after retained Qwen MLX4bit/context8192. No alternate model was requested.

### Context-window audit

All observed prompts fit the verified context: maximum provider-reported input 3229 plus the reserved 4096 output budget equals 7325, below 8192. No YourMeow history/message truncation occurred. The preflight proxy's maximum estimate was only 1999; its 512-token margin is **not a guaranteed conservative bound** and should not be represented as exact tokenizer accounting. The live observations fit, but larger future contexts require an engine-matched tokenizer or a genuinely conservative admission bound. This limitation is preserved rather than claiming exact preflight safety. Requested maximum output is a ceiling, not a guarantee of a complete visible response.

## Recommendation and remaining limits

Keep NegoCat's provisional OFF default and existing production loop. None of A–D demonstrated reliable end-to-end task success. Do not promote C based on its shorter failed runs or low reasoning count. Investigate phase-completion protocol reliability first, then compare ON/OFF synthesis on frozen, identical retained states with tools disabled. The few observed synthesis calls do not establish a general quality benefit from ON.

Planning ON deserves targeted follow-up for avoiding unknown tool arguments and batching grounded requests, but it also produced truncation/empty answers and incomplete work. More thinking did not guarantee arithmetic correctness. No trained adaptive router, semantic grounding enforcement, automatic escalation, retries or token-budget changes were implemented.

The original 18 cases are unchanged. The five new tasks are a development set; one repetition, heterogeneous task lengths, interleaved trajectories and nonrandomized baseline ordering limit inference. Different generated tool-call IDs make later contexts byte-different even when early arguments match. Temperature0 does not make all trajectories identical. Five exact shared-context groups (the initial planning inputs) are indexed for future read-only comparisons; no chosen/rejected training labels were fabricated.

## Executed verification

| Check | Actual result |
|---|---|
| YourMeow Python3.13.12 |191 passed,1 skipped,3.77s|
| YourMeow Python3.11.15 |191 passed,1 skipped,3.71s|
| Base-only optional-dependency environment |31 passed,33 skipped,0.36s|
| NegoCat Python tests |18 passed (latest wheel environment2.72s)|
| Frontend Vitest |45 passed|
| Existing offline Playwright suite |9 passed,16.0s|
| Live Qwen-only settings/override test |1 passed; no inference sent by this UI check|
| Actual live task executions |20 balanced phase runs +5 original-loop runs,113 normalized invocations|
| Ruff lint/format, Prettier, frontend production build |passed|
| Both local Python sdist/wheel builds |succeeded|
| Updated regular wheels in both NegoCat environments |installed; pip check reports no broken requirements|

The Qwen-only browser check confirmed registration availability, disabled provider/custom-model fields, default off and explicit on selection. Screenshot: [actual Qwen-only settings](screenshots/m461-qwen-only-settings.png), captured with the explicit ON override selected. Screenshots remain ignored local artifacts. Empty/truncated UI behavior has deterministic frontend and actual WebSocket/runtime tests; the live CLI also observed both a4096-reasoning-token length completion and an empty stop completion failing correctly. No live claim is made that server-side inference stops immediately on client cancellation; cancellation propagation and stream closure have deterministic regression coverage.

One frontend unit run transiently timed out waiting for a preference-save fixture while other test/build processes were active; its isolated rerun and the final complete frontend suite passed without weakening assertions. Verification processes are kept sequential for final checks. Existing historical screenshots overwritten by offline browser tests were restored from the Git index; the new screenshot is separate.

## Changed implementation and review paths

YourMeow: optional registration availability in `studio/registry.py`, registration/enforcement in `studio/server.py`, filtered discovery in `studio/models.py`, generation enforcement/blind response filtering in `studio/preferences.py`; derived completion issues in `core/models.py`, failed terminal handling in `runtime/graph.py`, requested-mode metadata in `inference/models.py` and `backends/litellm.py`, recorded failed invocation classification in `sessions/recorder.py`; opt-in `experiments/phased.py`; corresponding Studio settings/metrics/error rendering and regression tests. No database migration or model-specific framework code was added.

NegoCat: Qwen-only/default policy in `negocat/agent.py`; Studio registration and thinking override in `examples/studio.py`; chat/session and verification/evaluation command defaults; `examples/evaluate_adaptive_reasoning.py`, `examples/score_adaptive_reasoning.py`, consumer/scoring tests and README. Domain prompt/tool implementations are unchanged. The working tree already contained prior uncommitted NegoCat thinking/limit changes and engineering-lessons additions; they were preserved and extended.

The versioned artifact directory contains exact tasks, manual-observation summary, the documented ground-truth correction, the failed optional-dependency harness batch, complete balanced/original-loop runs, per-invocation JSON, chronological events, automated scores, attributed Codex reviews, aggregate analysis, exact-context groups and explicit invocation/run correlation indexes. `file-manifest.json` lists changed paths. No original18-case fixture or historical Liquid artifact was rewritten.

### Final reproduction and review commands

```bash
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python examples/studio.py --thinking off --model qwen/qwen3.5-9b \
  --provider lmstudio --base-url http://127.0.0.1:1234/v1
# Open http://127.0.0.1:8000; select Thinking on explicitly to override.

# Use NEW output directories; no automatic retry-until-success.
.venv/bin/python examples/evaluate_adaptive_reasoning.py \
  --tasks ../YourMeow/docs/examples/adaptive-reasoning/m461-2026-11-27/tasks.json \
  --output /tmp/new-adaptive-balanced --repetitions 1
.venv/bin/python examples/evaluate_adaptive_reasoning.py \
  --tasks ../YourMeow/docs/examples/adaptive-reasoning/m461-2026-11-27/tasks.json \
  --output /tmp/new-adaptive-original --configurations loop-off
.venv/bin/python examples/score_adaptive_reasoning.py /tmp/new-adaptive-balanced \
  --ground-truth ../YourMeow/docs/examples/adaptive-reasoning/m461-2026-11-27/tasks.json
```

The scorer leaves subjective fields unavailable until a separately attributed review is supplied with `--inspection`. Existing inspection annotations apply only to their original runs; do not reuse them as judgments of new generations. Nothing was committed, pushed, tagged, published or publicly deployed. The test Studio host was stopped after verification; the user's LM Studio server and installed models were left running/installed.

To rebuild the **offline derived** analysis and correlation indexes for the preserved dataset (no inference/tool execution):

```bash
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/python docs/examples/adaptive-reasoning/m461-2026-11-27/analyze.py \
  --root docs/examples/adaptive-reasoning/m461-2026-11-27
```

This rewrites only derived analysis/index files, leaving original invocation/event/result records unchanged. It expects the versioned batch layout and already generated score files. New experiment outputs need their own attributed reviews; these annotations are not transferable labels.

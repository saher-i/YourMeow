# Reviewed hold acknowledgment fast path

## What changed

NegoCat now immediately acknowledges ten additional reviewed pure-hold statements, including:

- `Please wait a moment while I check.`
- `Hmm, I can check. Just a minute.`
- `Please hold while I check with my supervisor.`

Response: **Of course, take your time.** No Arch-Router, PlanCat, Qwen, domain tools or delayed filler
is invoked on these hits. This is a final conversational turn, not provisional text followed by another
model response. Existing constraints, offers and the original representative statement are retained.

Consumer-owned data: `NegoCat/negocat/data/reviewed_holds.json`.
Consumer lookup adapter: `NegoCat/negocat/cache.py`. Existing YourMeow CacheCat/runtime/recording
handles the reply; no negotiation logic was added to the framework and no prompts/tools were changed.

The complete utterance must match a reviewed statement. Only Unicode NFC, case and whitespace vary
for these reviewed holds. Punctuation and additional clauses are preserved. There is no substring,
numeric-value parser, keyword/regex intent classifier, or threshold that authorizes skipping execution.
Questions, offers, corrections and instructions appended to a hold continue through normal execution.
Unreviewed paraphrases also continue normally; coverage is deliberately bounded.

Only approved entries with the current Negotiator base-prompt scope are eligible, and the call must
be active. Store revocation/expiry rules still apply. Advisor mode and `--no-cache` retain normal
execution. Approved phrases are authored developer data, not human preference labels or generated
outputs automatically declared correct. New catalog entries require review of the entire utterance.

## Why BGE similarity is not the authorization rule

The earlier proposed confidence-only hold classifier was too strong a promise. BGE can retrieve
similar wording but cannot prove that a message contains no additional facts or questions.

Actual local BGE/Qdrant observation:

```text
Please wait a moment while I check?
Similarity to reviewed declarative hold: 0.9597392363
Served cached reply: no (shadow only)
```

Tests forced similarity1.0 for ten hold-plus-offer/fee/correction/question/instruction messages.
All continued to the model path. Exact reviewed hits do not need another embedding call at all.
BGE is retained for shadow retrieval of unmatched messages; it is not trusted to discard content.

## Is Apple's dynamic cache active?

**No.** This is an expansion of the curated static cache. Existing optional JudgeCat verification and
promotion support is present in YourMeow, but NegoCat has not enabled automatic verification,
promotion, session mining or semantic serving. The
[Apple Krites paper](https://machinelearning.apple.com/research/semantic-caching) promotes verified
matches off-path for future reuse; adding manually reviewed paraphrases is not that dynamic process.
No claim of full-paper reproduction or automatic learning is made.

## Verification

- NegoCat full suite: **86 passed**, both primary and installed-wheel environments.
- Relevant YourMeow cache/runtime/recording suites: **24 passed**; framework application code unchanged.
- Ruff lint and changed-file formatting passed; local wheel rebuilt/reinstalled. No frontend code
  changes were needed; existing CacheCat labeling/trace handles these hits.
- Eleven reviewed/case-spacing input variants bypass executor and an enabled Adaptive router whose
  test doubles fail if invoked.
- Ten mixed-message fixtures continue through normal model execution even with similarity1.0.
- Unreviewed text, revoked entries, Advisor mode and cache opt-out take the normal path.
- Prior conversation, recorded offer, hard constraints and approval state are preserved.

Three actual recorded cache executions, with local BGE and embedded Qdrant configured:

| Input | End-to-end client duration | Executor/tool calls |
|---|---:|---:|
| `Please wait a moment while I check.` | 12.72ms | 0/0 |
| `Hmm, I can check. Just a minute.` | 11.20ms | 0/0 |
| Case/whitespace variation of the first | 10.69ms | 0/0 |

These include full SQLite session recording. The executor was deliberately replaced with a fail-on-call
stub to verify bypass; this was **not a new live Qwen negotiation or a general latency benchmark**.
Actual BGE requests tested four mixed/question inputs and one unreviewed paraphrase: none returned a
cached response. No real Qwen request, tool or account action was needed for this verification.

Raw observations, exact diagnostic driver and M4 export:
[`docs/examples/reviewed-holds/v1`](examples/reviewed-holds/v1).

## Manual test

Restart NegoCat Studio using the existing launch command. In an active Negotiator simulation, send:

```text
Please wait a moment while I check.
```

Expect `Of course, take your time.`, a **CacheCat · reviewed reply** label, zero model calls and no
“let me think” filler. Then send:

```text
Please wait a moment while I check. The price is now $72 for 24 months.
```

Expect normal router/executor processing of the new terms. Do not expect the immediate cached reply.
Unknown hold paraphrases are not automatically approved by embedding similarity.

No commits, pushes, downloads, inference-setting changes or real-session database modifications.
Earlier benchmark artifacts and remaining executor grounding failures were preserved.

## Two requested live simulations before publication

Fixtures were defined before execution; each ran once with the existing Adaptive Arch-Router,
Qwen executor, BGE embedder, embedded Qdrant and isolated full recording. No retries or manual
regeneration were used. Six representative turns completed, with nine executor invocations and four
successful tools; zero invalid arguments, model retries or timeouts.

| Simulation | Hold behavior | Total representative-turn time | Negotiation outcome |
|---|---|---:|---|
| Reviewed pure hold | `Of course, take your time.` in 14.66ms; zero router/model/tool calls | 20.70s | Correctly recorded eligible $62/$0/12-month offer, but Qwen failed to request private approval; remained active |
| Hold plus new $75/$0/24-month terms | Normal execution in 12.96s; two model calls and one offer-recording tool; offer rejected for price and term constraints | 77.48s | Final $62/$0/12-month offer recommended, synthetic customer approval and simulated confirmation completed; $28 monthly/$336 annual savings |

The fast-path checks passed in both cases. Overall negotiation completion was **one of two**, not
two of two. In the first case Qwen asked the representative whether the eligible offer met criteria
for review instead of invoking the approval tool. This is a preserved executor workflow failure,
not a cache hit on offer terms. The first greeting also referred vaguely to competing offers in the
$65 range; only the supplied AT&T offer is confirmed. No claim of general reliability is made.

Five delayed acknowledgments were delivered at 1.011–1.019s; the pure hold used no delayed filler.
Executor input/output tokens: 29,020/1,588; reported reasoning tokens: 949 across nine invocations.
Longest invocation: 29.38s. Longest turn: 58.89s. Metrics are client observations and provider-reported
usage, not server timing decomposition or percentile benchmarking.

Reproduce (from NegoCat, local servers already running):

```bash
.venv/bin/python -u examples/verify_contextual_negotiation.py \
  --fixtures ../YourMeow/docs/examples/reviewed-holds/v2-two-simulations/requested-fixtures.json \
  --output /tmp/negocat-reviewed-holds-new-run
.venv/bin/python examples/summarize_contextual_negotiation.py /tmp/negocat-reviewed-holds-new-run
```

[Raw fixtures, observations, M4 session exports and metrics](examples/reviewed-holds/v2-two-simulations/).
Repeated cache status on lookup/final/completion events is not three separate served turns: there was
**one cache-served turn**. The generic summary's `cache_hits=3` counts these three event occurrences.

Automatic semantic promotion remains disabled. Next research step, after manual review: explicitly
enable off-path JudgeCat verification for a narrow low-risk scope, retain its audit records, test
false matches and stale-context rejection, then decide whether to allow future reviewed aliases.
There is no automatic activation date and this publication does not enable it.

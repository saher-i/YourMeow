# Negotiator feedback, context and model-call deadline improvements

## Implementation and retry semantics

The generic runtime now supports an opt-in total executor backend-call deadline, including the
entire stream. NegoCat provisionally selects **90 seconds per call**, keeping the 180-second backend
request timeout and 300-second whole-turn deadline. Generic defaults remain disabled.

After a timeout there is **at most one same-settings retry per user turn**. It shares the allowance
with empty-budget recovery: enabling both does not create two retries. The original thinking mode,
model, messages, tool definitions and output budget are retained. Completed tools are not repeated.
A retry is skipped if there is insufficient time for a full configured attempt or no model-call
capacity remains. User cancellation and the overall deadline stop execution rather than retry.
A second timeout ends the run with model_timeout. Client streams are closed; server cancellation
is still best-effort rather than a guaranteed immediate GPU stop.

Timeouts create separate model_failed invocation records, without fabricated output or usage.
Studio labels timed-out attempts failed even when a later retry succeeds, clears provisional drafts,
and displays the timeout retry step. Historical records remain readable; no database tables changed.

NegoCat feedback changes:

- recording_status explicitly describes successful bookkeeping; assessment separately supplies
  eligibility, all violations, can_recommend, and next_actions without revealing private maxima.
- Known arithmetic separates current price from target/offer price, recurring savings, twelve-month
  cost including known upfront fees, and savings after fees. Missing fees are not assumed zero.
- Comparison against the previous recorded offer supplies separate monthly-price, upfront-fee and
  twelve-month cost deltas. It does not automatically rank or accept offers.
- Model-facing offer state is compact and reference-based; full records remain in session metadata.
- New tool-role messages embed JSON objects rather than another escaped JSON string. Historical
  exact recorded wire inputs and Preference Lab contexts are not rewritten.

A twelve-month cost projection is not total liability for a longer contract, nor a promise that
unspecified taxes, charges or future price changes do not exist. Computation reuses existing
arithmetic helpers without adding a calculator/model round trip.

## Live verification

Three fresh independent six-turn streaming simulations used the same predefined financial fixtures
as v1, the same Qwen 4-bit model, temperature 0, output budget 4096 and current inference engine.
The update is a **bundle**, not a controlled attribution study of each component. Prompts/data
representation and deadline policy changed together. No inference-server settings were changed.

**18/18 user turns completed; 33/33 executor model invocations completed; 15 tool executions
completed without argument errors or domain rejection errors. All three reached customer approval.**
Synthetic customer controls then approved the specific recorded offer; no real account actions or
human preference labels were generated. Invalid offers were correctly marked ineligible—this is
not a tool execution failure.

| Scenario | Baseline fifth turn | Updated fifth turn | Final reviewed offer | Monthly / annual recurring savings |
|---|---:|---:|---:|---:|
| user_style_90 | 300.03s, failed | 35.59s, completed | $62 | $28 / $336 |
| higher_bill_110 | 300.03s, failed | 38.30s, completed | $76 | $34 / $408 |
| corrected_terms_100 | 300.03s, failed | 44.21s, completed | $68 | $32 / $384 |

The baseline stopped each scenario on its failed fifth turn. Updated runs allowed the next
predefined representative statement after a failure, but **that option was never exercised**, because
all updated turns completed. Final-offer results were not available in the baseline and must not be
presented as a matched final-stage comparison.

### Timeout decision using measured inference times

- Individual calls: **mean 20.20s**, median 19.16s, range **6.53–33.79s**, n=33.
- Whole turns: **mean 37.11s**, maximum **69.63s**, n=18. Longer turns contain multiple model calls.
- New live timeout/retry count: **0**. The 90-second policy was not naturally triggered in these runs.
- Baseline *completed* calls averaged 20.01s; ordinary generation did not become generally faster.
  The important observed difference was avoiding the three previously budget-exhausted follow-ups.

Keep **90 seconds provisionally**: it offers headroom above the current completed-call distribution.
If future completed calls average around 60s, retaining at least 90s is sensible, but the mean alone
cannot establish a safe tail cutoff. Review completed-call spread, timeout/censored attempts,
context size, concurrency and hardware load. Do not automatically shrink the limit to the current
20s mean or treat this small development sample as a universal latency guarantee.

The 90-second timer did not cause the observed short replies by interrupting long ones: every new
call finished below it. The timeout/retry mechanism is verified deterministically with short controlled
deadlines, ON/OFF preservation, ongoing-stream activity, cancellation, shared budgets, insufficient
remaining time, no tool re-execution, and full/metadata recording. No natural live timeout recovery
success is claimed.

### Same-step comparison

For the $72 step's post-tool invocation, input size was 4893 tokens before versus 4882 after;
latency was 165.69s with 4096 reasoning-only output tokens before, versus 17.91s and 328 total
output tokens after. For $83: 4893→4890 input tokens, 166.41→17.47s. For $78: 4869→5075 input
tokens, 166.96→19.55s. This is not a large prompt-token reduction; the new calls generated much
less output. Clearer feedback is a plausible contributor, but we cannot isolate its effect from
other representation changes, request variation or model nondeterminism.

## Remaining model limitations observed

- The first and third greetings still invented customer tenure (“a customer for a while”).
- One greeting inferred satisfaction with service without that fact being supplied.
- The third initial counteroffer said it was flexible on contract length despite a hard duration
  cap. It did not accept an invalid contract, and trusted approval checks remained in force, but
  this language is undesirable and not proof of reliable negotiation behavior.
- No new invalid argument/source-reference errors occurred. Speech avoided the previous false
  $95-versus-current-bill claim and did not call the fee-waived offers globally cheaper.
- All executor thinking was ON because Arch-Router remained unavailable; PlanCat was disabled.
  These results do not verify adaptive router accuracy or a thinking-OFF quality/latency comparison.

Actual outputs and failures are retained. The changes improve interface clarity and boundedness;
they do not enforce semantic grounding or guarantee future task success.

## Verification

- YourMeow Python 3.13: **379 passed, 1 skipped**.
- YourMeow Python 3.11: **379 passed, 1 skipped**.
- Base dependency isolation: **38 passed, 44 skipped**.
- NegoCat: **55 passed** in both regular consumer environments.
- Frontend: **66 passed**; offline browser suite: **17 passed**.
- Ruff, formatting, Prettier, frontend production build, both Python wheel builds and consumer pip
  checks passed. Updated wheels were installed locally; installed Python source bytes were checked.
- Initial concurrent verification encountered a static-asset build race and one async UI assertion
  failure. After the build completed, final suites passed; test expectations were not weakened.
- No extra live browser campaign was performed. Live negotiations used programmatic streaming
  through the same runtime, recorder and profiling boundaries.

## Public configuration and files

```python
from yourmeow.runtime.models import RuntimeConfig

limits = RuntimeConfig(
    model_timeout_seconds=90,
    max_model_timeout_retries=1,
    max_empty_response_retries=1,  # shared allowance, not a second retry
    max_execution_seconds=300,
)
```

Framework changes: runtime/models.py, runtime/graph.py, sessions/recorder.py, llm/structured.py;
Studio App.tsx, state.ts, components/ExecutionStatus.tsx and invocations.ts; focused runtime,
recording, structured-history and frontend tests; runtime/session/protocol documentation.
Consumer changes: negocat/agent.py, negotiation.py, prompts.py; domain tests, README and the
verification helper's explicit continue-after-failure option. Existing historical artifacts remain intact.

## Evidence and reproduction

[Raw v2 artifacts](examples/negotiator-timeouts/v2/) include exact fixtures, full per-session exports,
results.json, profile-summary.json, invocations.jsonl, turns.jsonl, final model catalog metadata,
and a retained backup of the dedicated verification database (sessions.sqlite3). The user session
DB was not used. v1 remains unchanged.

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --provider mlxserve --tool-calling structured --session-db ~/.yourmeow/sessions.sqlite3
# Open http://127.0.0.1:8000 and start a new conversation after restarting Studio.

python examples/verify_negotiation_sources.py \
  --fixtures examples/fixtures/negotiation-timeouts-v1.json \
  --stream --memory --continue-after-failure --output /tmp/negocat-feedback-profile-new
python examples/summarize_negotiation_timeouts.py /tmp/negocat-feedback-profile-new
```

Use a new output directory. No commits, pushes, tags, publication, model downloads or persistent
inference settings changes were performed.

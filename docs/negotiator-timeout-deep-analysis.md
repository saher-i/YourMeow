# Deep inspection of the three timed-out negotiation turns

Source inspection and recorded-evidence analysis only. No new inference, hidden-reasoning extraction,
server setting changes, production code edits, or retry-policy changes were performed.

## 1. First turn: $72/month, 12 months, zero upfront fees

Run `a0953639-33b7-4483-8be9-d48e3be07c1b` in user_style_90-session.json.

### Step A — Router

One Arch-Router request failed in about 0.012s. The request-scoped fallback set executor thinking ON.
PlanCat was disabled. There was no secondary router, planner inference or routing between tool rounds.
This failure barely contributed direct latency, but determined the reasoning mode for all three calls.

### Step B — Model invocation 1: 26.14s

It received the actual conversation and requested record_negotiation_offer with the correct
$72/12-month/zero-fee terms and source_ref=turn:5. It also generated provisional speech.
That speech was not a final answer: the model had not yet received trusted eligibility assessment.

The provisional statement “better than the $70 with the $20 fee” did not distinguish upfront cost
from twelve-month total ($864 versus $860). Promoting it directly to final speech would bypass the
observation step and preserve potentially inaccurate claims; it is not a safe automatic optimization.

### Step C — Tool: 0.267ms

The tool succeeded in recording the offer, and correctly reported ineligible because the monthly
price violated the customer's private maximum. It returned actual savings, $18/month and $216/year.
These are arithmetic versus the current $90 bill, not an endorsement or permission to accept.
There was no bad identifier, argument rejection, extra arithmetic tool call or repeated execution.

### Step D — Model invocation 2: 165.69s

The previous 15 wire messages were preserved, then the assistant action and matching tool result
were appended: 17 messages, 4,893 input tokens. First generated-token timing was 5.43s.
The provider reported 4,096 output tokens, all reasoning, zero final content, finish_reason=length.

The matched engine block reports prefill 920.1 tokens/sec and decode 25.6 tokens/sec. It says JSON
schema enforcement is deferred until the reasoning boundary, but does not report reaching that
boundary for this failed call. The long time was spent generating tokens, not executing SQL/tools
or validating final JSON. This observation does not reveal or establish what the model was thinking.

### Step E — Model invocation 3: 108.16s

The existing empty-budget recovery policy resubmitted the same messages, schema and provenance.
There was no new representative message, tool result, error feedback, changed budget or changed
thinking setting. Temperature remained zero. The client hit the original 300-second turn deadline.
The engine observed client_disconnect after reporting 2,623 generated tokens on this retry.
Those engine-log counts are separate observations; recorded provider usage for the interrupted
invocation remains unavailable and must not be retroactively filled with guessed token breakdowns.
No tool was rerun. The retry produced no usable response before the deadline.

## 2. Second turn: $83/month after $80 + $30 upfront

The offer was correctly recorded and rejected for price. First invocation took 32.48s; the tool
0.212ms. The second invocation received 4,893 input tokens and exhausted 4,096 reasoning tokens
after 166.41s. The identical-request retry was interrupted after 101.09s. Engine logs report
25.5 decode tokens/sec and 2,452 generated retry tokens before client_disconnect.

The same five-stage sequence occurred, despite different prices and a different customer brief.
There was no new tool failure, extra planner, repeated tool execution or context-window overflow.
The client's first-token measurement on the failed call was 5.66s.

## 3. Third turn: $78/month after $75 + $15 upfront

The first invocation took 24.73s; the correct recording/eligibility tool took 0.242ms. The second
call received 4,869 input tokens and exhausted 4,096 reasoning tokens after 166.96s. Its identical
retry was interrupted after 108.31s. Logs report 25.4 decode tokens/sec and 2,638 generated retry
tokens before client_disconnect. First-token timing on the failed call was 5.68s.

Again the tool had already supplied an unambiguous ineligible price assessment. No additional
inference was needed to *calculate* that assessment; the model was being asked to compose its next
utterance or choose another legitimate action after observing the result.

| Scenario | Model #1 | Offer tool | Empty model #2 | Interrupted retry #3 |
|---|---:|---:|---:|---:|
| user_style_90 | 26.14s | 0.267ms | 165.69s | 108.16s |
| higher_bill_110 | 32.48s | 0.212ms | 166.41s | 101.09s |
| corrected_terms_100 | 24.73s | 0.242ms | 166.96s | 108.31s |

## 4. Unnecessary work and interface burdens

### Confirmed avoidable cost: the same failed request is repeated without new information

Retries consumed another 101–108s per turn without a usable answer in this sample. This policy was
explicitly requested, not an accidental SDK retry. There is currently no evidence that it helps these
cases. Temperature zero and unchanged input do not guarantee identical generation, but the retries
provide no new information that could resolve the underlying difficulty. A bounded deadline would
contain the cost; it would not establish why the model fails or guarantee successful recovery.

### Confirmed routing availability issue: Adaptive became Always ON in practice

Arch-Router was unavailable on every turn. The fallback was functioning as configured, but none of
these calls received an actual reasoning-benefit decision. Restoring router availability is a
separate operational step. It might reduce unnecessary reasoning on straightforward turns, but
these recordings do not prove which mode the router would choose or its quality effect.

### Confirmed representational overhead: double-encoded tool results

ActionProtocol.messages embeds the already-serialized ToolResult string inside another JSON object:

```json
{"type":"tool_result","result":"{\"success\":true,\"output\":{...}}"}
```

A structured object could retain the same information without another JSON-string layer. On the
first failed call, the three tool-result messages occupy 852, 824 and 825 bytes; flattening only the
inner string would make them 780, 754 and 755 bytes. That saves 212 bytes total, not thousands of
tokens. It removes needless escaping/interpretation work, but cannot honestly be blamed for 166s
without a controlled comparison. Historical exact recorded inputs must remain unchanged.

### Confirmed duplicated context: detailed offer snapshot plus full tool history

The first failed request contains 18,485 content bytes, of which 12,619 are system-message content.
The second/third requests are 18,715/18,702 bytes. These are byte counts, not token proportions.
The structured protocol includes all four tool definitions (about 5.2KB as serialized definitions).
The second system message contains detailed previous offers, while their original records also
appear in conversation tool results. Current-turn results are appended, not duplicated as extra calls.

The snapshot is explicitly labeled PREVIOUS OFFER RECORDS and omits the newly recorded offer, while
the latest tool result contains it. This is historical/request-start state, not proof of incorrect
storage. However, the model must combine snapshot state, historical protocol and latest results.
A compact, explicit model-facing state projection could reduce this burden while retaining full
records for audit. Deleting all protocol history or current-state information would be unsafe.

Prompt growth contributes prefill cost, but first-token timing is about 5–6s and server prefill is
about 873–920 tokens/sec here. It does not account for the remaining roughly 160s of generation.
The prompt plus output budget fits the reported 17,408-token context window.

### Hypothesis: our result vocabulary asks the model to reconcile too many meanings

A record can legitimately contain tool success=true, confirmed=true, status=rejected and
eligibility=ineligible. These mean recording succeeded, the representative proposed it, and customer
constraints reject it. They are logically consistent, but small models can confuse these concepts.
The instruction also distinguishes private maxima, aspirational targets, truthful leverage, fee
waivers, correction references and speech restrictions. All are reasonable requirements, yet the
combined contract is verbose. This may contribute to reasoning difficulty; these traces do not
prove that any single clause or field caused the loop.

A clearer consumer-owned model-facing result could separate recording_status, representative
confirmation, eligibility, violated constraint categories and allowed next actions, without exposing
private thresholds. This is an interface experiment to test, not an implemented or proven fix.

### Not confirmed unnecessary: the post-tool model invocation itself

The existing loop correctly lets the model read the actual tool result before producing a final
reply. It protects against responding based on assumed eligibility or imagined tool success.
For pure bookkeeping, a separately designed terminal-action contract might eventually avoid that
round trip. Simply displaying model #1's provisional text as final is not that design and is unsafe.
No such runtime change is proposed without explicitly defining and testing the contract.

## 5. What is ruled out, and what remains unknown

Confirmed: nine relevant offer writes across the scenarios were sub-millisecond, source/offer
references resolved, PlanCat was disabled, no domain tools repeated, no hidden verifier ran, and the
retry kept exactly the same recorded wire messages/schema. Only three executor calls occurred in
each timed-out turn; this was not a many-round tool loop.

The engine's automatic cache had a zero budget under reported pressure and cached-input tokens were
zero. This adds prefill work, but the observed prefill/first-token timings do not explain the long
decode. No cache changes are needed to establish that distinction.

Unknown: the internal semantic cause of the prolonged reasoning, whether a shorter context/clearer
result vocabulary would prevent it, whether thinking OFF would remain correct on these exact
contexts, and whether these identical retries would eventually finish beyond the deadline. We did
not inspect hidden reasoning or run new inference to claim those answers.

## 6. Recommended next sequence

1. Keep the evidence. Do not promote provisional text or bypass eligibility checks.
2. Establish a per-invocation total deadline to bound waiting; retain explicit thinking settings.
3. Reconsider paying for unchanged retries given the observed 0/3 deadline-censored recovery.
4. In a separate controlled comparison, flatten tool-result JSON and test a concise typed offer
   assessment/state projection. Change one representation at a time using the exact failed contexts.
5. Test router availability separately, rather than treating fallback ON as a successful adaptive decision.

No production behavior was changed during this investigation.

## Evidence

- [Machine-readable comparisons and matched engine-log windows](examples/negotiator-timeouts/v1/deep-analysis-evidence.json)
- [First full recorded session](examples/negotiator-timeouts/v1/user_style_90-session.json)
- [Second full recorded session](examples/negotiator-timeouts/v1/higher_bill_110-session.json)
- [Third full recorded session](examples/negotiator-timeouts/v1/corrected_terms_100-session.json)
- [Benchmark report](negotiator-timeout-benchmark-report.md)

Implementation inspected: NegoCat agent.py, negotiation.py, prompts.py; YourMeow runtime/graph.py,
llm/structured.py, llm/providers.py, backends/litellm.py, and the actual MLX Serve log. No application
code changes or new inference requests were performed, so no regression-pass claim is added.

## 7. Follow-up: detailed improvements for the second and third scenarios

### Second scenario: $110 current bill, $70 target, $80 private maximum

- $95/24 months/zero fee: correctly rejected for price and contract. The final reply incorrectly
  called $95 “$25 more than what I'm paying now.” It is $25 above the target but $15 below the
  current bill. This is a grounding error in a completed turn, not a calculator failure.
- $80/12 months/$30 fee: correctly rejected for upfront fee. Recurring savings are $30/month,
  but twelve-month cost is $990 and net savings versus the $1,320 current annual bill are $330.
- $83/12 months/zero fee: correctly rejected for price. Twelve-month cost is $996 and net
  savings $324. Removing the fee increases twelve-month total by $6; it does not make the offer
  globally better. The provisional reply accurately identified the $13 target gap, but its “better”
  description did not explain the trade-off.
- After the recording result: 166.41s of budget-exhausted reasoning, then a 101.09s retry cut off
  by the turn deadline. Tool time was 0.212ms. The model did not complete another action.

### Third scenario: $100 current bill, $65 target, $75 private maximum

- $85/24 months/zero fee: correctly rejected for price and contract. The spoken reply focused on
  price and failed to address the unacceptable contract; it also invented being on a “tight budget.”
- $75/12 months/$15 fee: correctly rejected for upfront fee. Twelve-month cost $915; recurring
  savings $25/month but net first-year savings $285 versus the $1,200 current annual bill.
- $78/12 months/zero fee: correctly rejected for price. Twelve-month cost $936; recurring
  savings $22/month, net annual savings $264. It costs $21 more over twelve months than the
  previous offer. The provisional text again called it “better” without qualifying which dimension.
- After the recording result: 166.96s of budget-exhausted reasoning, then a 108.31s interrupted
  retry. Tool time was 0.242ms. There was no repeated execution or identifier problem.

“Better” could refer only to the upfront-fee dimension; we cannot prove the model intended a
whole-cost claim. The problem is unqualified trade-off language, and neither offer met all hard
constraints. The long calls generated no final speech, so their provisional wording must not be
reported as a completed final answer.

### Proposed improvement sequence, not implemented

1. Add a total wall-clock invocation deadline, provisionally 60s, and explicitly review unchanged
   retry cost. Preserve thinking settings and the overall deadline; do not promise recovery.
2. Enrich the existing deterministic offer assessment with current price, actual offer price,
   recurring savings, known-horizon total cost and net savings after fees. Expose comparisons
   only with a defined common horizon and known terms; unknown fees remain unknown, not zero.
   Prefer reuse of existing arithmetic functions over another model or calculator round trip.
3. Separate “record saved” from “eligible to recommend,” and return violated constraint categories
   and permitted next actions without revealing private maxima. Keep all violated categories
   visible, so price discussion does not conceal an unacceptable contract or fee.
4. Flatten serialized tool JSON and reduce duplicated historical state in a separately tested
   model-facing projection. Keep exact audit records and historical Preference Lab inputs intact.
5. Compare each change independently on the exact failed inputs. Do not change prompts, output
   schemas, thinking policy and context together or attribute improvements to the wrong variable.

No deterministic transcript keyword parser, automatic offer acceptance, hardcoded scenario reply,
additional LLM verifier or hidden-reasoning inspection is proposed. These are evidence-supported
interface improvements; their effect on generation latency and semantic correctness is unverified.

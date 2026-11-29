# Negotiator provenance repair and three live simulations

## Confirmed failure and implementation

Run `deb41ac4-b33e-43f4-9ae3-d57080d5c6ae` copied a statement UUID incorrectly,
causing a source validation failure before eligibility assessment. The resulting generic error
was misinterpreted as provider offer unavailability. This was not a constraint-validation failure.

NegoCat now resolves `source_ref=current` or `turn:N` against actual session representative
statements. Model calls no longer require source UUID copying. Unknown/cross-session references
are rejected, never guessed or fuzzily repaired. Internal `source_turn_id` provenance remains
unchanged in saved records. The model can still choose an incorrect valid source or misread facts.

The third live scenario exposed the same clerical issue in `supersedes`: the model omitted part
of an offer UUID. An actionable domain result enabled correction on its next call. Final code
therefore also returns/resolves stable `offer:N` references for replacement and recommendation.
Exact legacy offer UUIDs remain accepted for compatibility; malformed references remain rejected.
No schema migration, new runtime, or semantic parser was added.

The first scenario's final speech included the literal control words “Then wait.” Final code
separates `representative_message` from internal instructions in approval tool output.

## Live procedure and results

Three independent synthetic text negotiations, two representative turns each, were run sequentially
against the installed Qwen MLX Serve model. Full recording used a dedicated temporary SQLite DB,
not the user's session database. The exact fixtures were saved before inference. No outputs were
rewritten, no failed trajectories were manually retried, and no real account actions occurred.
Existing bounded empty-budget retry policy remained enabled but no extra manual retries were added.

Configuration: `mlxserve`, `lmstudio-community/Qwen3.5-9B-MLX-4bit`, localhost:11234,
temperature 0, max output 4096, request timeout 180s, execution deadline 300s per turn.
PlanCat disabled. Adaptive routing tried LM Studio Arch-Router; it was unavailable on all six
turns, so executor thinking was ON throughout. These runs do not verify successful Arch routing.
Backend calls were non-streaming programmatic executions, not browser interactions.

| Scenario | Actual behavior | Turn durations | Model/tool calls | Approval savings |
|---|---|---|---|---|
| Constraint violations | Recorded/rejected $75 and 24 months; recorded eligible final $62/12 months/no fee; requested approval | 31.62s + 70.29s | 5 / 3 | $28 monthly, $336 annual |
| Missing fee | Asked for genuinely unstated fee; recorded explicit zero when supplied; referred $63 offer | 19.54s + 107.76s | 4 / 2 | $27 monthly, $324 annual |
| Corrected contract | Rejected 24 months; first correction used mangled supersedes UUID; domain error returned; model corrected UUID and referred $64/12 months | 40.13s + 90.58s | 6 / 4 | $26 monthly, $312 annual |

Durations rounded from client-measured per-turn values; sums are not independent end-to-end
call measurements. Each case reached awaiting_customer_approval, then an explicitly synthetic
customer control approved the reviewed offer. Saved confirmations are simulation-only and include
the correct price, fees and contract term. No real human preference labels were created.

The approval, recorded terms and arithmetic checks passed in these three examples. They are not
proof of general negotiation quality. The incomplete first offer in the missing-fee case was not
recorded because the model asked clarification without calling a tool. Wording remained somewhat
repetitive. Source reference correctness does not ensure correct extraction or stronger bargaining.

## Additional fixes and verification boundary

The three live runs used the source-reference fix. Offer-reference aliases and spoken/control
separation were implemented afterward based on their observed failures. Those additional fixes
are covered by deterministic tests; the three full trajectories were not rerun after those changes.
The original failed call and awkward utterance remain in the artifacts.

Final NegoCat suite: **53 passed**. Ruff passed. Local wheel built and installed in both consumer
environments; installed source checked against checkout. Framework runtime/frontend behavior was
not modified in this fix. No additional browser or live post-fix alias-quality claim is made.

## Evidence and reproduction

- [Exact fixtures](examples/negotiator-source-refs/v1/fixtures.json)
- [Actual turn outputs, metrics and routing traces](examples/negotiator-source-refs/v1/results.json)
- [Constraint session](examples/negotiator-source-refs/v1/constraints-session.json)
- [Missing-fee session](examples/negotiator-source-refs/v1/missing_fee-session.json)
- [Correction session, including failed supersedes call](examples/negotiator-source-refs/v1/correction-session.json)
- [Structured review](examples/negotiator-source-refs/v1/review.json)
- [Temporary DB manifest](examples/negotiator-source-refs/v1/manifest.json)

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/verify_negotiation_sources.py --output /tmp/negocat-source-check-new
python -m pytest -q
python examples/studio.py --provider mlxserve --tool-calling structured --session-db ~/.yourmeow/sessions.sqlite3
```

Use a new output directory and new Studio conversation after restarting. No commits, publishing,
model downloads, or persistent inference-server setting changes were performed.

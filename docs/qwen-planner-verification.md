# Qwen as PlanCat planner: actual verification
NegoCat now defaults to `qwen/qwen3.5-9b` for planning as well as execution. Planner thinking is explicitly **OFF**. Liquid remains selectable for comparison, with its thinking option unset. The generic framework receives consumer-defined planner presets; there is no Qwen/Liquid logic in the generic runtime or UI.

The existing one-upfront-call architecture is unchanged. Native JSON Schema requests, strict Pydantic validation, Adaptive execution, explicit overrides, cancellation, request isolation and thinking-ON fallback remain in place. No inference optimization, server setting change, model download, commit or push was performed.

## Scope and settings

Two synthetic requests were executed once each, sequentially, using the actual LiteLLM connector, LangGraph runtime, tools and M4 recording. Separate full-recording sessions used a dedicated temporary SQLite database, not the user's database. There was no retry or excluded warmup; these are smoke observations, not controlled benchmarks.

- Planner: Qwen, temperature 0, max output 1024, request/deadline 30 seconds, `reasoning_effort=none`, native `response_format=json_schema`.
- Executor: same Qwen identifier/endpoint, temperature 0, max output 4096, request timeout 180 seconds, run deadline 300 seconds, Adaptive reasoning.
- The one overall deadline still includes planning. ON/OFF is set per request, not by changing model residency or shared agent/backend configuration.

## Actual results

| Case | Planner classification | Executor recommendation | Planner latency | Planner input / output / reasoning tokens | Total execution wall latency | Recorded run duration | Executor calls / tools |
|---|---|---|---:|---|---:|---:|---:|
| greeting | simple | OFF | 28.363 s | 1713 / 58 / 0 | 32.425 s | 32.416 s | 1 / 0 |
| complex_negotiation | moderate | ON | 14.589 s | 1877 / 305 / 0 | 97.374 s | 97.336 s | 4 / 5 |

Both plans passed strict validation; neither used fallback. The planner itself had thinking OFF in both cases, even when it recommended executor thinking ON. Provider-reported reasoning tokens are numeric zero, not inferred from an absent field.

Total wall latency wraps the recorded execution call, excluding agent construction, metadata snapshots and cleanup. Recorded duration starts at the recorder boundary. Planner duration includes request/serialization/validation overhead. Server-side queueing, prefill, schema compilation and decode breakdowns were not measured. Qwen was already listed as loaded before the slow greeting; attributing 28.36 seconds to model loading would be unsupported. The greeting planner came close to its existing 30-second limit. No timeout or token budget was changed to hide this.

## Exact planner outputs and context

### greeting

User request:

> Hello.

Actual normalized visible planner output:

```json
{"complexity": "simple", "thinking": "off", "justification": "The user has only sent a greeting; no task parameters or negotiation goals are provided, so no tools are needed yet.", "checklist": [], "constraints": [], "missing_information": []}
```

Run ID: `3d557c70-d3ab-4f1f-8906-baad2485af21`. Status: `completed`. Planner fallback reason: none.

Executor usage: 1387 input, 84 output, 0 reported reasoning tokens across 1 calls. Reasoning tokens are reported separately and are not added again to completion-token totals.

### complex_negotiation

User request:

> My current service bill is $120 per month. I have three confirmed offers: A costs $70 per month with a $180 upfront fee and a 24-month contract; B costs $80 per month with no upfront fee and a 12-month contract; C costs $65 per month with a $300 upfront fee and a 12-month contract. My hard constraints are at most $85 monthly and a contract no longer than 12 months. Use the available tools to compare all offers, validate eligibility, and recommend the eligible offer with the lowest first-year total cost including upfront fees. Also calculate savings for a hypothetical counteroffer of $75 monthly, no upfront fee, and 12 months. Distinguish confirmed offers from that hypothetical counteroffer.

Actual normalized visible planner output:

```json
{"complexity": "moderate", "thinking": "on", "justification": "The user provides specific offers and constraints but requests multiple distinct actions (compare, validate, calculate savings) that require careful sequencing and argument preparation based on the tool schemas.", "checklist": ["Extract and structure the three confirmed offers (A, B, C) with their monthly costs, upfront fees, and contract lengths.", "Extract the user's hard constraints (max $85 monthly, max 12 months contract).", "Prepare arguments for compare_offers using the current bill ($120) and the three offers.", "Prepare arguments for validate_offer for each offer against the max monthly bill ($85) and max contract months (12).", "Prepare arguments for calculate_savings using current bill ($120) and hypothetical counteroffer ($75).", "Plan the order of execution: compare offers first, then validate eligible ones, then calculate savings for the hypothetical scenario."], "constraints": ["Do not invent missing values for offers or constraints; use the user-provided data exactly.", "Distinguish clearly between confirmed offers and the hypothetical counteroffer in all outputs.", "Ensure the compare_offers tool is called with all required arguments before proceeding.", "Ensure the validate_offer tool is called with the max_monthly_bill and max_contract_months arguments.", "Do not call calculate_savings until the current and target bills are explicitly established in the conversation flow."], "missing_information": []}
```

Run ID: `24f6a2fa-0de2-49be-a521-4affb848e0d6`. Status: `completed`. Planner fallback reason: none.

Executor usage: 8987 input, 1961 output, 999 reported reasoning tokens across 4 calls. Reasoning tokens are reported separately and are not added again to completion-token totals.

## Tool execution and final-answer inspection

For the complex case, actual tools executed once for comparison, three times for eligibility validation, and once for hypothetical savings:

- A: first-year cost $1,020; rejected because 24 months exceeds the 12-month constraint.
- B: first-year cost $960; eligible.
- C: first-year cost $1,080; eligible despite a lower monthly rate.
- Best eligible first-year offer: **B**.
- Hypothetical $75 counteroffer: **$45 monthly / $540 annual savings** against $120, explicitly distinguished from confirmed offers.

These checks were defined by the supplied prices, fees and constraints. The recorded tool results and final answer agree. This is transparent deterministic/manual inspection, not an LLM judge or a general task-success benchmark. The six-item plan preserves the $85/12-month limits in its checklist; its constraints list also includes tool-use guidance, rather than being solely a verbatim list of user constraints.

Actual complex final response:



Here's your complete analysis:

## **Offer Comparison (vs. Current $120/month)**

| Offer | Monthly Cost | Upfront Fee | Contract | 1st Year Cost | 1st Year Savings |
|-------|-------------|-------------|----------|---------------|------------------|
| A | $70 | $180 | 24 months | $1,020 | $420 |
| B | $80 | $0 | 12 months | $960 | $480 |
| C | $65 | $300 | 12 months | $1,080 | $360 |

## **Validation Against Your Constraints ($85 max monthly, max 12 months contract)**

| Offer | Valid? | Reason |
|-------|--------|--------|
| A | ❌ **INVALID** | Contract (24 months) exceeds your 12-month limit |
| B | ✅ **VALID** | Meets all constraints |
| C | ✅ **VALID** | Meets all constraints |

## **Eligible Offers (B and C) - Lowest First-Year Cost**

| Offer | Monthly | Upfront Fee | 1st Year Total Cost |
|-------|---------|-------------|---------------------|
| B | $80 | $0 | **$960** |
| C | $65 | $300 | $1,080 |

**🏆 Recommended Offer: B** with the lowest first-year total cost ($960).

## **Hypothetical Counteroffer Savings**

For a counteroffer of **$75/month, no upfront fee, 12 months**:
- **Monthly Savings:** $45
- **Annual Savings:** $540

---

**Summary:**
- **Best confirmed offer:** B ($960 first-year total)
- **Best hypothetical target:** $75/month (would save $540/year vs. current $120)
- **Offer A is ineligible** due to contract length exceeding your 12-month limit

Would you like me to help you negotiate for the hypothetical $75/month counteroffer, or would you prefer to proceed with Offer B?

## Independent thinking and model reuse evidence

[Captured request metadata](examples/plancat/qwen-planner-verification-v1/requests.json) contains seven actual completion requests: two planner calls and five executor calls.

- Every request addresses `lm_studio/qwen/qwen3.5-9b` at the same LM Studio endpoint.
- Both planner requests have `reasoning_effort=none`, `response_format=json_schema`, and no executable tool definitions.
- Greeting executor request: `reasoning_effort=none`.
- All four complex executor requests: `reasoning_effort=high`.

Native catalogue snapshots before and after each case show exactly one Qwen loaded instance,
ID `qwen/qwen3.5-9b`, context length 8192, parallel setting 4. That parallel setting is not four
loaded model instances. Liquid was installed but not loaded. Separate Python backend clients
reuse the same model identifier; the application issued no model-load/unload/instance commands.
Snapshots are point observations, not continuous memory telemetry or proof about unobservable
server-internal transient allocations.

## Studio

The real Studio was opened in Chrome through Playwright. The planner dropdown offered Qwen and
Liquid, defaulted to Qwen, displayed planner thinking OFF, cleared it to provider-default when
Liquid was selected, and restored OFF on Qwen selection. Executor policy remained Adaptive.
No chat submission/inference occurred during this separate settings check.

[Actual settings screenshot](screenshots/qwen-planner-settings.png).

Model presets are suggestions, not a new allowlist: custom identifiers remain supported. Executor
allowlists are unchanged. Credentials and request timeouts are excluded from browser preset metadata.

## Verification

- YourMeow Python 3.13 and 3.11: **232 passed, 1 skipped** each.
- Base environment without optional extras: **38 passed, 35 skipped**.
- NegoCat: **21 passed** in each local environment.
- Frontend: **49 passed**; TypeScript/Vite production build passed.
- Offline Playwright: **10 passed**; additional real Studio planner-dropdown check passed.
- Ruff and Prettier passed; local framework and consumer builds/installs succeeded; dependency checks passed.
- The live verification was two programmatic full-runtime executions, not an extra browser chat campaign. The real-browser check separately exercised model selection without inference.

New tests check consumer planner OFF versus executor ON, Liquid's unset thinking configuration,
explicit planner override preservation, generic credential-free planner presets and dropdown
switching without leaking OFF into Liquid. Existing runtime, fallback-ON, cancellation, recording,
privacy, preference and historical inspection regressions remain covered.

## Files changed in this update

NegoCat: `negocat/agent.py`, `examples/studio.py`, `tests/test_agent.py`, new
`examples/verify_plancat.py`, README.

YourMeow: `yourmeow/studio/{registry,server}.py`, `apps/studio/src/types.ts`,
`components/Settings.tsx` and its tests, `tests/test_planning_studio.py`,
`apps/studio/e2e/plancat.spec.ts` (live default expectation), PlanCat/engineering docs, README,
this report and the new versioned raw artifacts. Existing earlier worktree changes were preserved.

No planner runtime, planning schema, tool implementations, executor system prompt, fallback policy,
or inference-engine settings changed in this update.

## Reproduce and manually compare

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
# Open http://127.0.0.1:8000 and inspect Settings → Planner model.

# Compare Liquid without applying an unsupported thinking setting:
python examples/studio.py --planner-model liquid/lfm2.5-1.2b

# Planner override is separate from executor override:
python examples/studio.py --planner-thinking off --thinking on

# Two-case verification; output directory must not already exist:
python examples/verify_plancat.py --output /private/tmp/new-qwen-plancat-verification
```

The verification script writes full normalized recordings and a metadata-only request capture.
Its temporary database path is in `manifest.json`; it does not modify the user's actual session
DB. The caller should choose a new output directory to preserve previous evidence.

Raw artifacts: [greeting](examples/plancat/qwen-planner-verification-v1/greeting.json),
[complex negotiation](examples/plancat/qwen-planner-verification-v1/complex_negotiation.json),
[manifest](examples/plancat/qwen-planner-verification-v1/manifest.json).

This verifies integration and two concrete decisions. It does not establish general routing
accuracy or justify performance claims against earlier Liquid runs with different context and
execution conditions. Existing semantic grounding, server-side cancellation and synchronous-tool
cancellation limitations remain. No new inference optimization was attempted.

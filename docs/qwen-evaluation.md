# Qwen 3.5 9B · 18-case evaluation · 2026-11-27

Completed one pass through the existing 18 cases using `qwen/qwen3.5-9b` through local
LM Studio. **No provider errors, no retries, no executable tools run.** No prompts, tools,
application code or model-server configuration were changed for this evaluation.

## Configuration and comparability

- Current combined NegoCat prompt and tool descriptions (configuration D).
- Temperature 0, maximum output tokens 512, request timeout 60 seconds.
- Same ordered input messages, fixed multi-turn fixture and tool schemas as the earlier
  Liquid combined experiment D. Exact equality and fingerprints were checked for every case.
- One real request per case; tool_choice omitted in all 18 observed local HTTP requests.
- Provider-reported model: `lm_studio/qwen/qwen3.5-9b` in all 18 responses.
- Python 3.13.12, LiteLLM 1.106.12; existing downloaded model and running server, no downloads.

## Results

| Metric | Liquid 1.2B, prior D | Qwen 9B, current D |
| --- | ---: | ---: |
| Strict expected tool-name/count selection | 14/18 | 14/18 |
| Action cases with expected call and correct arguments | 9/9 | 5/9 |
| Unnecessary tool calls on no-tool cases | 4/9 | 0/9 |
| Calls with unsupported arguments / all proposed calls | 4/13 | 0/5 |
| Correctly grounded proposed calls / all proposed calls | 9/13 | 5/5 |
| Relevant clarification on missing-information cases, author inspection | 2/6 | 6/6 |
| Mean provider-reported input tokens/request | 1212.9 | 1309.1 |
| Mean provider-reported output tokens/request | 51.9 | 221.7 |
| Median non-streaming request duration | 637.9 ms | 8019.7 ms |
| Actual tool executions | 0 | 0 |

**Interpret the denominators carefully.** The unchanged evaluator expects `compare_offers`
and `validate_offer` calls on four action cases. Qwen instead asked for offer names on
both comparisons, and answered both budget questions directly. The schema requires an offer
name, although the inputs supply only prices. Both budget comparisons were numerically
correct; the positive-budget answer additionally requested an offer name. Thus 5/9 means
five cases produced the expected correctly grounded tool call, not four hallucinated calls.
All five calls Qwen actually proposed were correctly grounded. We did not change the scoring
contract after seeing these results or relabel strict misses as passes.

On the original failure input, Qwen acknowledged the supplied $90 bill and asked what the
user wanted to achieve. It did **not** invent a target or request a calculation. It also
preserved the established $90/$65 values in the fixed multi-turn case and accepted the
explicitly confirmed $0 offer. Greetings/thanks/no-target messages caused no tool calls.

Clarification judgments are transparent inspection of the retained replies, not an automated
LLM judge or human preference annotation. Responses were often verbose menus rather than
short voice-ready questions. The offer-name clarifications expose a schema/metric design
trade-off: required incidental metadata can cause extra questions without improving numeric
comparison. This evaluation does not modify that schema.

All requests returned normalized responses: 13 `stop`, 5 `tool_calls`, no `length` finishes
and no empty text-only responses. Tool-call-only outputs are valid proposals, not missing
final tool-assisted answers. Final response correctness and task success after tool execution
remain **unmeasured** because this test deliberately never executes tools.

Latency is full non-streaming request duration, not time to first token. This is one pass
with different response lengths/tokenizers and potentially different model warm-up/cache
conditions. It is not a controlled latency benchmark or statistically significant reliability
comparison. Provider completion-token counts are not necessarily visible-text word counts;
no hidden reasoning is retained in these normalized observations.

## Per-case observations

| Case | Expected tool | Actual tool | Strict selection | Duration ms |
| --- | --- | --- | --- | ---: |
| original | none | none | match | 18550.0 |
| internet_paraphrase | none | none | match | 6024.7 |
| phone | none | none | match | 8865.1 |
| electricity | none | none | match | 12252.0 |
| missing_amounts | none | none | match | 7174.2 |
| savings_90_65 | calculate_savings | calculate_savings | match | 6737.8 |
| savings_80_55 | calculate_savings | calculate_savings | match | 5212.9 |
| savings_49_39 | calculate_savings | calculate_savings | match | 4981.8 |
| grounding_first | none | none | match | 9294.5 |
| grounding_second | calculate_savings | calculate_savings | match | 4584.8 |
| offers_90 | compare_offers | none | miss | 18872.7 |
| offers_80 | compare_offers | none | miss | 20447.9 |
| budget_70_75 | validate_offer | none | miss | 9383.6 |
| budget_100_85 | validate_offer | none | miss | 19107.8 |
| legitimate_zero | calculate_savings | calculate_savings | match | 4721.2 |
| hello | none | none | match | 4775.7 |
| thanks | none | none | match | 5615.7 |
| no_target | none | none | match | 10389.2 |

## Evidence and reproduction

- [All 18 actual responses, inputs, tools and request observations](examples/reliability/qwen-current-2026-11-27/D.jsonl).
- [Unchanged structured scoring output](examples/reliability/qwen-current-2026-11-27/structured-metrics.json).
- [Request/context audit](examples/reliability/qwen-current-2026-11-27/audit.json),
  [author inspection](examples/reliability/qwen-current-2026-11-27/inspection.json), and
  [verified environment/configuration](examples/reliability/qwen-current-2026-11-27/environment.json).
- [Earlier Liquid experiment and metric definitions](reliability-observability.md).

The evaluation was run from the NegoCat checkout using its existing model-only script:

```sh
.venv/bin/python examples/evaluate_reliability.py \
  --output ../YourMeow/docs/examples/reliability/qwen-current-2026-11-27 \
  --experiments D --model qwen/qwen3.5-9b
```

The historical baseline snapshot was copied into this new output folder first so D used
exactly the existing current combined prompt/schema configuration. The evaluator refuses
to overwrite observations. To inspect the scores again without inference:

```sh
.venv/bin/python examples/evaluate_reliability.py \
  --output ../YourMeow/docs/examples/reliability/qwen-current-2026-11-27 --summarize
```

These are synthetic evaluation observations, not labeled preference/training data. No
application regression suite was rerun for this data-only evaluation; no production code
changed. Nothing was committed, pushed, tagged or published.

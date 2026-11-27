# Synthetic reliability observations

These are actual local LM Studio responses to synthetic negotiation examples, not real user
transcripts, human preference labels or training-ready DPO pairs. A–D have different prompts
or tool descriptions and must not be treated as identical-context preference candidates.

Each JSONL row retains exact inputs, definitions, configurations, normalized responses,
fingerprints, usage, duration and an allowlisted local HTTP body observation. Headers and
credentials are never captured. `baseline.json` was captured before changing instructions.
The four variants were each run once over 18 cases; failures are preserved.

`structured-metrics.json` is reproducible with NegoCat's `examples/evaluate_reliability.py
--output PATH --summarize`. `summary.json` also includes explicitly described author
inspection of clarification behavior; it is not an automated LLM judge or human annotation.

The full-recording runs, metadata/cancellation record and browser audit are separate live
runtime checks. They do not retroactively supply task-success labels for model-only ablations.
See [the full report](../../reliability-observability.md) for denominators and limitations.

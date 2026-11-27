# Synthetic live verification artifacts

These requests/responses were produced by the existing local LM Studio model during
M4.5 browser verification. Automated selections are explicitly synthetic and excluded
from normal exports. They are not genuine human judgments or training recommendations.

`recorded-comparison.json` preserves actual unsupported target-zero tool proposals.
`candidate-audit.json` proves equal normalized inputs and an unchanged tool counter.
The text comparison and native/DPO exports preserve actual redundant/truncated outputs.
Cancellation, restart and deletion evidence describes checks against a dedicated temporary
database. See [the full report](../../m45-verification.md) for interpretation and limitations.

The primary test dataset and its owned source session were deleted. These report artifacts
are deliberate retained synthetic copies; they contain no real user conversation or keys.

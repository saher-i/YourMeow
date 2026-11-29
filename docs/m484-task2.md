# M4.8.4 Task 2 — structured actions

The optional `ModelConfig.tool_calling="structured"` strategy generates a deterministic action
schema and tool-usage prefix from registered definitions. Native remains the default. Each tool
branch binds its name to its argument schema, including relocated local `$defs` references.
No native `tools` are supplied with `response_format:json_schema`. A pure adapter normalizes
validated actions to ordinary AgentResponse/ToolCallRequest instances; the original graph and
ToolExecutor execute them. Normalized history stays strategy-independent; wire history serializes
assigned call IDs and tool results as data. No extra model call selects the action type.

Partial streamed JSON is buffered, not executed/displayed as assistant text. Completed JSON is
independently validated without coercion, duplicate keys/nonfinite values are rejected, truncated
responses fail even if a partial object parses. Provider finish reasons are preserved separately
from structured validation errors. Schema/raw action are retained only in full invocation records;
metadata/off recording does not capture private request content. Existing profiler wrappers delegate
preparation so recording sees the actual normalized wire messages.

Live evidence is preserved under `docs/examples/constrained-tools/`:

- Generic OFF typed fixture: native produced invalid nullable arguments; structured executed the
  actual typed tool and received the actual result (2 model calls /1 tool).
- Generic ON typed fixture: native invalid nullable arguments; structured returned no visible output
  despite reported reasoning tokens. It failed safely with zero tool executions.
- Structured dependent streaming: three actual additions, first2+3 and4+5, then5+9; final14.
- Structured two-turn conversation remembered the reference word maple.
- Live truncated output: failed, zero executions. Live cancellation: provider stream was opened and
  closed, request persisted cancelled, zero executions. This does not prove server-side inference stopped.
- Original Negotiator fixture, structured Adaptive: calculators selected, no offers tracked; later ON
  decisions returned empty structured outputs. A final-answer savings statement was also wrong.
- Original Negotiator fixture, structured Always OFF: all five turns completed and all selected
  calculator/comparison calls were structurally valid. No offer-tracking/approval tools were selected.
- Native Adaptive comparison is retained separately, including validation failures and unsupported
  loyalty claims. Task1 prevented repeated invalid-argument tool executions.

Structural reliability does not establish correct tool selection, math, privacy-aware speech or
successful negotiation. No approval success is claimed for these live runs. Native remains available;
Adaptive decisions are not silently overridden to conceal the structured+thinking-ON limitation.
The final report supplies exact counts, latencies, outputs and limitations.

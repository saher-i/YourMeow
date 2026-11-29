# Structured tool calling — JSON envelope v2

## Current design

The model may use native tool calling (unchanged default) or `ModelConfig(tool_calling="structured")`.
Structured mode generates a simple object envelope without root/nested `anyOf`, then applies the exact
registered argument schemas deterministically in Python. This deliberately separates JSON syntax from
per-tool validity. It is not a claim that the inference engine enforces every argument schema.

```text
Optional router / planner → existing LangGraph model node
  → final JSON envelope → strict parse → envelope validation
  → validate ALL calls against their registered tool schemas
  → normalize calls with IDs → existing ToolExecutor → model loop
```

No new orchestration loop or repair call is added. Duplicate JSON keys, nonfinite/overflowed numbers,
unknown tools, response actions containing tool calls, empty response actions, invalid argument types, missing required arguments,
extra forbidden arguments and incomplete completions are rejected. The full batch is checked before any
normalized call is created. One invalid call means no call in that batch executes. Successful repeated
calls remain supported. Native `invalid_arguments` retains its per-user-turn non-retryable restriction.

## Wire format

Conversational action:

```json
{"action":"respond","content":"What monthly rate are you targeting?"}
```

Tool action:

```json
{"action":"tool_calls","calls":[{"tool_name":"registered_name","arguments":{}}]}
```

The wire schema constrains object fields, action/tool enums, arrays and argument objects. Arguments are
intentionally open JSON objects at this layer. Registered schemas and usage descriptions remain in a
deterministically ordered system prefix. Local validators enforce the actual selected tool's schema,
including its nullable, numeric, enum, nested-reference and required-field rules without coercion.

A response action must have nonblank content and no nonempty calls. A tool action needs at least one
call and may include assistant content. Such content is provisional, not a final answer or proof of
execution; tool arguments still undergo full-batch validation before execution. The content/calls wire
fields are optional so this remains compatible with
older action documents. Their action-specific requirements are enforced locally. Historical recorded
v1 union schemas continue to be used unchanged for exact-context Preference Lab generation; they are
not silently rewritten to v2.

## Providers

- `lmstudio` / `lm_studio`: existing native integration and thinking mapping preserved. Its observed
  thinking-ON/structured-output channel problem remains a provider limitation.
- `mlxserve`: explicit local OpenAI-compatible provider adapter, default endpoint
  `http://127.0.0.1:11234/v1`; request-scoped `enable_thinking` maps the existing ON/OFF option. No
  cloud credentials are required, and no model is downloaded or server started by YourMeow.
- Other providers remain explicitly unsupported for this structured adapter until verified.

MLX Serve discovery reads `/v1/models`. ON/OFF availability is based on its documented API contract
and a verified model listing, not a claim that every checkpoint will use reasoning tokens. Actual
reasoning counts remain separately provider-reported. Planner/router configurations stay independent.

## NegoCat Studio

With MLX Serve already running and discovering the existing Qwen files:

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --provider mlxserve --tool-calling structured --session-db ~/.yourmeow/sessions.sqlite3
```

Executor: Qwen on MLX Serve; Arch-Router: existing LM Studio endpoint on1234; PlanCat: OFF;
reasoning: Adaptive. Keep LM Studio running for Arch-Router. If the router is unavailable, the existing
recorded fallback selects thinking ON. The MLX Serve-discovered Arch-Router directory failed to load
in our smoke test; the CLI therefore keeps the existing LM Studio router default. It does not silently
claim that both models ran on MLX Serve. Explicit `--router-provider`, `--router-model` and
`--router-base-url` remain available. Qwen is not intentionally loaded in both servers.

Use `--thinking on` or `--thinking off` for explicit executor overrides. To bypass routing for a direct
configured run use `--no-router`; these are intentional overrides, not hidden fallbacks. Existing
LM Studio commands still work because defaults remain unchanged.

## Debugging and privacy

Choose **Full · saved locally** before starting a new chat to retain exact prepared inputs, the wire
schema, raw final action, original tool definitions, normalized output and diagnostics. Expand
**Run details → Model call → Output → Action validation details**. Diagnostics contain category,
call index, registered tool name and validation paths/rule names, never invalid values or raw provider
exceptions. Off/metadata policies do not gain private transcript capture.

The recorder remains authoritative for historical traces. Raw JSON remains buffered until completion. A recognized respond/content string can stream as a clearly labelled provisional draft; final validation replaces it, and failure/cancellation removes it. Tool calls still require complete validation. Reasoning content is never converted into actions or persisted as hidden reasoning. A length stop,
empty final content or malformed JSON is an explicit failure; there are no hidden retries, invented
values, coercion, automatic token increases or partial-batch execution.

## Limits and evidence

This makes parsing and execution boundaries explicit; it does not guarantee semantic grounding or
that every model output becomes executable. Numeric values can pass schemas while being unsupported
by the conversation. Thinking can still exhaust its entire output budget. Native calling remains a
compatibility alternative. No custom KV cache, engine patch or inference optimization is required.

Historical [v1 report](m484-verification.md), [MLX Serve schema limitation](mlxserve-verification.md),
and [current v2 verification](structured-envelope-verification.md) distinguish actual observations.

Newly converted tool-role messages embed parsed JSON results as objects instead of escaped JSON
strings, with a string fallback for non-JSON text. Legacy recorded wire messages are not rewritten
or re-converted, so exact-input Preference Lab comparisons retain their original representations.
Full protocol/audit history is retained; this change does not reconstruct history from visible chat.

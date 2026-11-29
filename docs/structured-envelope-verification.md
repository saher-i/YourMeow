# Structured JSON envelope v2 — implementation and verification

## Outcome

Implemented a simple generation envelope plus exact, deterministic per-tool validation. This avoids
relying on MLX Serve's root-anyOf behavior while preserving native calling and historical records.
It guarantees that invalid batches do not execute; it does not guarantee a usable model response,
semantic grounding or unlimited reasoning within a finite output budget.

## Architecture and public configuration

```mermaid
flowchart TD
  A[Optional Arch-Router / PlanCat] --> B[Existing LangGraph loop]
  B --> C[LiteLLMBackend: native or structured]
  C --> D[MLX Serve: thinking then simple final JSON envelope]
  D --> E[Strict JSON and envelope validation]
  E --> F[Exact registered schema validation for every call]
  F -->|All valid| G[Normalize IDs and existing ToolExecutor]
  F -->|Any invalid| H[Structured failure; zero batch executions]
  G --> B
```

- `tool_calling="structured"` now uses protocol v2. Wire schema is a root object with action enum,
  optional content, and calls with registered tool-name enums and open argument objects. No union,
  per-tool argument refs or engine-side claim of full argument enforcement remains in the wire schema.
- Exact tool schemas remain in deterministic instructions and in local validation. Every call is
  validated before any normalized call/ID is created. Existing executor validation remains a second
  boundary. Duplicate keys, NaN/Infinity/overflow, mixed actions, unknown names, empty responses,
  incomplete completions and schema-invalid arguments fail without coercion or retries.
- Additive `AgentResponse.structured_error_details` provides safe code, call index, registered name,
  validation paths and rule names. Values and raw schema errors are not included. Full recording
  exposes diagnostics in Studio's Output → Action validation details; metadata/off do not gain private
  response capture.
- Optional provider `mlxserve` uses the existing LiteLLM OpenAI-compatible transport, local endpoint
  `http://127.0.0.1:11234/v1`, no cloud API-key requirement, explicit request-scoped enable_thinking.
  Capabilities verify model listing and identify the documented API contract separately from actual
  provider-reported reasoning counts. Existing LM Studio mappings are unchanged.
- Studio discovers MLX Serve models and exposes its existing thinking controls. Planner/router model
  settings remain independent. No new runtime, connector library, queue, retry policy or cache.
- Legacy full union schemas remain unchanged when replaying exact recorded Preference Lab inputs.
  New fingerprints and saved schemas identify v2; old prompts and outputs are not rewritten.

## Actual live observations

Local existing Qwen3.5-9B4bit files, MLX Serve26.11.4, temperature0,max_tokens4096. Dedicated temporary
SQLite DB and full recording; no user's actual session DB was used. No hidden reasoning text retained.

| Case | Status | Executor calls | Actual tool calls | Wall time | Observation |
|---|---|---:|---:|---:|---|
| Savings, explicit OFF | Completed |2|1|8.114s|25 monthly /300 annual, actual calculator result and grounded final response|
| Savings, Adaptive | Completed |2|1|19.443s|Router failed; recorded conservative ON fallback; correct calculator/final response|
| Original offer comparison, ON, model-only | Unusable length stop |1|0 executed|162.601s|4096 output tokens, all4096 reported as reasoning; no final action|

Adaptive's router was explicitly tested on MLX Serve first. The API attempted to open the directory
`katanemo/Arch-Router-1.5B.gguf` as a GGUF file and failed EngineOpenFailed. This is a failed routing
attempt, not a successful decision. No silent router retry occurred. Executor ON was the existing
recorded fallback. Based on this evidence, the CLI keeps Arch-Router on the existing LM Studio
endpoint by default, even when Qwen uses MLX Serve. That mixed-provider default has a dedicated CLI regression test; a successful fresh LM Studio router classification was not live-verified in
this fix. If LM Studio is unavailable, fallback remains visible and ON.

The original ON model-only probe returned finish_reason=length, empty content and no proposed tool
calls. AgentResponse.completion_issue classifies it as output_budget_exhausted. It was not rerun with
increased tokens or extracted from reasoning. This is an unresolved reasoning-budget/model limitation,
not a parsing success. The fix does not eliminate it.

Actual HTTP bodies are retained in [artifacts](examples/constrained-tools/envelope-v2/requests.json).
There were six POST attempts:2 OFF executor,1 failed Adaptive router+2 executor,1 original ON probe.
Structured executor requests had no native tools; thinking controls used enable_thinking. The graph
session exports preserve real invocation inputs/results/history. No dummy tool results were invented.

## Deterministic and browser verification

- YourMeow Python3.13:337 passed,1 skipped.
- YourMeow Python3.11:337 passed,1 skipped.
- Optional base environment:38 passed,41 skipped.
- NegoCat:44 passed in both installed-wheel environments.
- Frontend:61 passed.
- Playwright offline browser:15 passed.
- Production frontend build, Ruff, Prettier and local wheel builds executed; final output summaries
  retained with these artifacts. Installed consumer packages were refreshed from local wheels.

New coverage includes simple envelope versus exact argument validation, complete-batch atomicity,
nullable/numeric/array/enum checks, unchanged nested local refs, forbidden remote refs, literal JSON
preservation, numeric overflow, invalid action combinations, legacy saved schemas, local provider
mapping without cloud credentials, metadata-only discovery, model absence errors, and Studio selection.
Existing streaming/cancellation/recording/preference suites remain in the full regression run.

An initial browser test reloaded after a tool completed but before the turn finalized, causing the
correct cancellation/history-exclusion policy to drop that incomplete turn. The test now waits for
final response and generation completion before refresh. It then verifies successful restored history
and switching back to native. No production history behavior was weakened to satisfy the test.

## Cleanup

Removed the obsolete engine-side per-tool union/schema-reference relocation machinery from the active
action encoder. Local reference safety checks remain. Archived one-off diagnostic driver code as text
rather than an active repository script. Redundant downloaded third-party source snapshots were moved
to `~/.yourmeow/diagnostics/mlxserve-20261128-source-snapshots/`, retaining hashes/source links with the
historical results. Prior experiment results, transcripts, databases and user-staged changes were
preserved. The failed experimental LM Studio engine patch remains historical only; no patch or new
inference-engine change is required by v2. No temporary server, model download or optimization was added.

## Manual launch

MLX Serve must already be running and discovering the existing Qwen files; keep LM Studio serving
Arch-Router on1234. This command does not download models or start inference servers:

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --provider mlxserve --tool-calling structured --session-db ~/.yourmeow/sessions.sqlite3
```

Open http://127.0.0.1:8000 . Stop the old Studio process with Ctrl+C first if it occupies8000, then run
the new command. Defaults:Qwen executor on MLX Serve11234,Arch-Router on LM Studio1234,Adaptive,PlanCatOFF.
Choose Full recording before starting a new chat for exact inputs, raw action and validation diagnostics.
Explicit --thinking on/off overrides bypass routing; --router-provider/model/base-url are independent.
A failed model request cannot be made safe and correct by JSON syntax alone.

## Remaining limitations

Generated arguments can remain structurally invalid or semantically unsupported; exact validation rejects
rather than repairs. Atomic batch rejection deliberately does not execute valid siblings of an invalid
call. Thinking may consume all tokens. This smoke test does not establish successful complex negotiation,
full native MLX Serve tool reliability or successful MLX Serve Arch-Router discovery. Application recording
and deleting sessions do not control engine cache lifetime. No guarantees of distributed exactly-once
side effects are introduced.

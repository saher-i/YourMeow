> Historical guide: Liquid-era boolean-output inference has been retired; see [current named-route guide](arch-router.md).

> Current update: NegoCat uses [Arch-Router through LM Studio](arch-router.md).
> The standalone Transformers classifier has been removed. Earlier generative-router measurements
> remain historical evidence; see [current verification](arch-router-verification.md).

# M4.8.1: lightweight Reasoning Router

This is the revised M4.8.1 design. It supersedes the requested planning-skipping router.
The router decides **whether extended executor thinking would help**, not whether to invoke
PlanCat. PlanCat remains independent, optional, and advisory.

```mermaid
flowchart TD
    U[User request and structured history] --> C{Executor policy}
    C -->|Adaptive with router enabled| R[One model-only Reasoning Router call]
    C -->|Explicit ON/OFF or no router| P{Optional PlanCat enabled?}
    R -->|Validated boolean or failure-to-ON| P
    P -->|Yes| A[One advisory PlanCat call]
    P -->|No| M[Existing LangGraph executor]
    A --> M
    M --> T[Registered validated tools]
    T --> M
    M --> E[Final response or terminal failure]
```

Routing and planning finish before execution. No pipelining, interleaved routing, replanning,
new planning protocol, or replacement agent loop was introduced.

## Decision rules

| Configuration | Behavior |
|---|---|
| Adaptive + router ON | One router request; false requests OFF, true requests ON |
| Invalid JSON/schema, timeout, empty/truncated response, provider failure | ON; retain sanitized router fallback reason; no retry |
| Always ON / Always OFF | Skip router inference; explicit setting wins |
| PlanCat ON | Invoke it once, independent of the router boolean and explicit thinking overrides |
| Router ON + valid plan | Router controls Adaptive thinking; plan remains advisory |
| PlanCat fails in Adaptive | ON, including when a valid router recommended OFF |
| Router OFF + PlanCat ON + Adaptive | Preserve PlanCat's validated ON/OFF recommendation, or ON on planner failure |
| Both components OFF | `configured` policy preserves the agent's existing model inference setting; explicit ON/OFF remains available |
| Cancellation or overall deadline | Stop; never start executor fallback after cancellation |

Adaptive is rejected when neither component can supply a decision. Studio changes the inactive
policy to **Configured executor thinking** when the last component is disabled. Enabling an
adaptive component restores Adaptive from that inactive mode; explicit ON/OFF stays explicit.

All selected executor settings are request-scoped copies and fixed across its model/tool loop.
Old configurations without a router still take the existing direct-to-PlanCat path. Agents
without either configuration retain the ordinary runtime. No shared backend/model settings are
mutated, and the existing overall timeout covers router, optional planner and executor.

## Public Python configuration

The existing `PlanningConfig` is retained as the backward-compatible configuration envelope.
Its `enabled` flag controls **only PlanCat**, not the independent nested router configuration.
The components have separate injected backend objects and model configurations.

```python
from yourmeow.planning import PlanCat, PlanningConfig, ReasoningRouter, RouterConfig
from yourmeow.runtime.graph import LangGraphRuntime

policy = PlanningConfig(
    enabled=False,  # PlanCat is optional
    model=planner_model_config,
    reasoning_mode="adaptive",
    router=RouterConfig(enabled=True, model=router_model_config, timeout_seconds=15),
)
runtime = LangGraphRuntime(
    planning=policy,
    router=ReasoningRouter(router_backend),
    planner=PlanCat(planner_backend),  # optional until enabled
)
```

The model configs and backends are supplied by the consumer. A router backend is required only
when routing is enabled **and** Adaptive is selected. A planner backend is required whenever
PlanCat is enabled. Ownership is explicit: `owns_backend=True` closes the corresponding client;
an agent closes its owned runtime with `owns_runtime=True`, as before. Backend client objects
are not separate inference weight instances.

No new dependency extra is required. Existing `llm`, `runtime`, `sessions`, and `studio` extras
retain their boundaries. Dataset/session inspection does not require a running inference server.

## Model-only boundary and strict output

`ReasoningRouter` receives the ordered user/assistant/tool conversation, excluding framework
system/developer instructions and tool-schema definitions. It considers the latest request in
that context. It does not summarize or silently truncate history; follow-up context can grow.
Its short generic prompt asks only for:

```json
{"requires_thinking": false}
```

`RouterDecision` is a strict, extra-forbidden Pydantic model. Strings such as `"false"`, old
`requires_planning` responses, additional checklist fields, tool calls and incomplete responses
are rejected. No keywords, regex classifiers, negotiation categories or hardcoded task decisions
exist in the framework. Scripted classifier branches exist only in deterministic test fixtures.

The router reuses PlanCat's model-only backend boundary. Native JSON Schema is requested where
supported; otherwise JSON is requested in the prompt and strictly validated. No executable tools
are supplied. Unsupported optional parameters are not blindly forwarded. There are no router
retries; NegoCat injects LiteLLM clients with retries disabled. Custom injected backends remain
responsible for any retries internal to their own implementation.

The existing `ProfilingBackend` now forwards native structured-output capability and profiles
structured calls through its existing timing/memory path. Wrapping a router or planner in the
profiler therefore does not silently lose schema-constrained output. LiteLLM's existing normalized
metrics are reused; no parallel profiling/telemetry subsystem was introduced.

## NegoCat defaults and controls

| Component | Default |
|---|---|
| Reasoning Router | Enabled, `liquid/lfm2.5-1.2b`, temperature 0, max output 32, 15-second deadline |
| PlanCat | Disabled; configured model `qwen/qwen3.5-9b`, thinking OFF, max output 1024, 30-second deadline |
| Executor | `qwen/qwen3.5-9b`, Adaptive; existing 4096 output / 180-second request / 300-second run limits |

These names/defaults live in NegoCat, not YourMeow's router/runtime. Router, planner and executor
are separate settings; planner thinking is independently editable. NegoCat's existing executor
allowlist remains Qwen-only. Generic consumers can register other model/backend choices.

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
```

Open **http://127.0.0.1:8000**. Restart an older Studio process to load the rebuilt package.
New chats remain temporary until a recording mode is explicitly selected.

```bash
python examples/studio.py                             # router ON, PlanCat OFF, Adaptive
python examples/studio.py --thinking off              # explicit OFF; router inference skipped
python examples/studio.py --thinking on               # explicit ON; router inference skipped
python examples/studio.py --no-router                 # both OFF; existing executor setting
python examples/studio.py --planner                   # router plus optional advisory PlanCat
python examples/studio.py --no-router --planner        # previous PlanCat-only Adaptive path
python examples/studio.py --planner --planner-thinking on
python examples/studio.py --router-model liquid/lfm2.5-1.2b
```

Router URL: `--router-base-url`; planner URL/model: `--planner-base-url`, `--planner-model`.
`--no-planner` explicitly disables optional planning. `--mock` remains offline. Terminal chat
also supports `--planner`, `--no-planner`, `--no-router`, and `--thinking on|off`.

Studio Settings expose independent enablement/model controls and executor policy. The planner
thinking selector offers provider-advertised options, retaining explicit current settings.
Credentials remain on the backend; model discovery and execution use the selected component's
credentials only at its matching provider/endpoint. An unused cloud router does not require cloud
acknowledgement when an explicit executor override skips it.

## Trace and persistence

`router_started`, `router_completed`, and `planning_disabled` extend existing runtime events.
`Run.planning.router` stores the nested routing trace in the existing JSON run payload. No new
SQL tables, second writer, checkpointing or migration/reset was needed. Old runs without this
optional field remain readable.

- Router trace: requested/reported model, strict boolean, status, skip/fallback reason, duration,
  usage, normalized inference metrics and prompt/config provenance.
- PlanCat trace: independently disabled/running/completed/fallback/cancelled, invoked flag,
  retained advisory output/metrics, recommended mode and applied executor mode.
- Executor invocation cards and metrics are unchanged. Run duration includes preflights.
- Router/planner usage is separate from existing executor-only usage/call aggregates.
- `fallback` denotes a failed/invalid preflight with a conservative request policy; it is not
  a successful classification. `skipped` denotes explicit override bypass; `disabled` denotes
  an inactive component. Unknown historical fields/metrics are not invented or set to zero.

Full recording retains normalized visible router output after redaction. Metadata recording
retains the boolean as derived execution metadata and content-free metrics/configuration, but
not raw output, prompts or transcripts. Recording off persists nothing. Raw preflight output is
excluded from ordinary live Studio transport. Router credentials join existing redaction secrets.
Process recovery marks running router traces interrupted even when PlanCat was disabled.

Opening historical traces is read-only and never invokes inference or tools. Cancellation can
stop the client task without proving that server-side generation or synchronous worker threads
have stopped; those existing limitations remain explicit.

## Manual smoke prompts and limitations

Try a greeting, a $90→$65 savings request, the three-offer negotiation and its correction in the
[actual verification report](reasoning-router-verification.md). Open Run details → Reasoning Router
for the actual boolean, latency, tokens, applied mode and fallback. PlanCat's separate card clearly
shows disabled or invoked; enabling it adds one advisory call, never a rigid checklist protocol.

The observed Liquid router returned true for all four smoke turns, including both simple requests.
It therefore **did not show selective reasoning benefit or latency reduction** in that sample.
Keep the requested default for manual testing, but use explicit OFF or disable the router for a
direct baseline. Do not mistake valid JSON for a good reasoning-benefit classifier.

An extra Liquid request can add decoding, model-switching, residency and memory costs. Both models
were resident after the first routed run in the smoke; server-side timing breakdowns/peak memory
were not measured. A short output does not guarantee low TTFT or small follow-up context. Future
prompt evaluation, embedding/classifier routing, or pipelined planning/execution are research
options only; none is implemented here. No cache, batching, KV, speculative decoding, training or
voice changes are part of M4.8.1.

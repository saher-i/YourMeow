# Architecture

Dependency direction: NegoCat → YourMeow. No framework module imports child agents.
Children own identity, prompts, tools and model selection. The base facade owns
message assembly and delegates execution through an injected ExecutionBackend.

AgentConfig contains identity and ModelConfig. Pydantic validates these frozen models;
each agent deep-copies its config, including subclass fields. Mutable subclass fields
are isolated, although frozen models do not recursively freeze containers. M1 kept authentication backend-owned; M2 adds an excluded SecretStr API key field.

Each invocation builds fresh system/user messages and collects tool descriptions.
ExecutionBackend.run is async; stream returns an async iterator; aclose releases
resources. Both execution methods accept config, messages and tools as keyword args.
AgentResponse normalizes content and finish reason. StreamEvent carries text_delta
or completed; backends must emit one completed response and propagate errors.
Message supports system, developer, user, assistant and tool roles. Structured tool
calls and execution are deferred. ToolDefinition stores a JSON input schema.
MockBackend explicitly echoes agent name and input with cooperative async streaming.

Backends are borrowed by default so callers can share them. owns_backend=True makes
the agent close the backend once. Async context managers close agents, which then
reject execution. Concurrent close during active execution is unsupported. Consumers
must explicitly close abandoned async iterators. No global clients, sessions or stores
are created.

M2 should add a LiteLLM backend adapter with provider normalization, credential and
resource ownership, streaming and error tests. M3 can compose a model connector inside
a LangGraph execution backend without changing child agents.

EvaClaw was reviewed for configuration, prompt assembly, provider isolation, injected
orchestration, registries and bootstrap lifecycle. Its application services and broad
dependencies were not adopted. No source was copied. Its AGPL license does not establish
a license choice for these independently authored packages.

## M2 extension

LiteLLMBackend implements the unchanged execution protocol. Provider resolution is
centralized in llm/providers.py; normalization and JSON validation are isolated in
llm/normalization.py. LiteLLM is imported only on backend construction, so base imports
and mock execution require no optional packages. Response/event models grow through
optional fields; existing M1 constructors and calls remain valid. The one M1 test that
rejected API keys now rejects another unknown setting: API keys are supported secret
configuration in M2. Explicit history is a keyword-only addition to the agent facade.

Retries occur only for transient transport errors and never after an observable stream
event. Cancellation is not caught. Stream cleanup runs in finally. No non-streaming
fallback, tool loop, embedding pipeline, provider warm-up or global environment mutation
is introduced. Exception causes are intentionally suppressed to avoid leaking provider
payloads. LiteLLM owns its shared connection pools; backend close only closes the facade.
M3 should compose this connector with a LangGraph backend and explicit tool execution,
keeping provider responses and SDK types behind this boundary.

## Implemented M3 runtime

The previously planned graph boundary now exists as the optional LangGraphRuntime.
See [runtime architecture](runtime.md) for native graph control flow, replacement state
updates, tool validation/execution, limits, event semantics, cancellation and custom
workflow/retrieval insertion. Direct ExecutionBackend calls remain available; they do
not execute tools. Runtime results explicitly distinguish completion from failure/limits.

## M4 session boundary

An optional ExecutionContext observer instruments both runtime execution paths without SQL,
provider payloads or storage ownership in the graph. SessionRecorder applies policy before
SessionRepository writes; SessionService manages explicit handles, execution reservation and
successful context. Studio and CLI are adapters to this service. Data inspection/export/replay
need neither inference nor the UI. [Sessions](sessions.md) documents the relational schema,
privacy, failure/recovery semantics and provider-independent provenance. Existing direct and
unrecorded runtime calls remain available unchanged.

## M4.5 preference boundary

PreferenceService reads exact M4 model invocation inputs or explicit custom context.
CandidateGenerator calls ExecutionBackend.run directly with independent configurations and
identical canonical messages/tools; it never enters LangGraph or ToolExecutor. Comparison
order and candidate identities are immutable; human decisions use transactional revisions.
Memory/SQLite preference repositories share M4 concurrency/deletion conventions. Studio
provides blind comparison and transport only. Native exports preserve tool proposals;
text-only DPO exports explicitly exclude unsupported tool context. See
[preferences](preferences.md) for privacy, provenance, migration and future JudgeCat boundaries.

## Controlled invocation replay baseline (M4.7.1)

The default LangGraph model/tools loop remains unchanged. The earlier phase-control implementation is preserved in a verified external local archive and is no longer installed or imported in the active package. Historical results and reports remain unchanged.

`yourmeow.inference.replay` reuses ExecutionBackend, profiling, normalized messages and retained-context validation for independent model-only comparisons. It accepts schemas rather than executable tools, never advances a trajectory, and rejects budget/context admission failures instead of truncating input. Empty/truncated responses remain explicitly unusable. Requested thinking stays separate from observed reasoning-token counts. See [the evaluation report](offline-reasoning-evaluation-report.md) for archive recovery, sources and actual results.

## Optional upfront PlanCat (M4.8)

An optional model-only PlanCat preflight precedes the existing LangGraph model/tools loop.
Its bounded structured decision supplies request-only advisory context and an executor thinking
setting. It neither executes tools nor changes the loop topology. Explicit ON/OFF wins; Adaptive
uses a valid recommendation and falls back to ON on planner failure. Cancellation never triggers
fallback execution. Existing recording stores the trace in `Run.planning` subject to policy.
Planner/backend configuration is consumer-owned. See [PlanCat](plancat.md).

## M4.8.1 revised Reasoning Router

The optional `ReasoningRouter` supplies only `requires_thinking` once per Adaptive request.
Explicit ON/OFF bypasses routing. Invalid/failed routing selects ON; cancellation stops.
PlanCat is independent: when enabled it runs once regardless of the boolean, supplies advisory
context, and fails conservatively to ON. Without a router, its original Adaptive recommendation
path remains. NegoCat now defaults to router ON / PlanCat OFF. See
[configuration and data flow](reasoning-router.md) and [actual evidence](reasoning-router-verification.md).


## LM Studio named-route reasoning (Arch-Router)

ReasoningRouter uses the existing model-only ExecutionBackend. RouterConfig uses the named-route contract; the Liquid-era boolean-output inference path has been
retired. Named routes describe thinking_on/thinking_off; strict
validation normalizes them to the same RouterDecision used by the unchanged LangGraph loop.
There is no local Torch classifier, worker, dispatcher or model cache in YourMeow. LM Studio owns
Arch-Router loading/inference. One request-scoped decision precedes the executor loop; optional
PlanCat is independent. Original routing inputs are private full-recording data, not ordinary live
transport. Scores from historical classifiers remain readable metadata only.
See [configuration](arch-router.md) and [measured verification](arch-router-verification.md).

## Consumer-owned interaction modes (M4.8.3)

An optional StudioInteraction adapter owns mode initialization, explicit customer controls,
agent binding and a JSON-serializable view/setup schema. SessionService serializes controls
and runs through the existing per-session lock. Default agent state hooks are no-ops;
recording remains optional. Domain state uses existing metadata, cleaned before persistence.
No new graph or database table is required. See [Negotiator Mode](negotiator-mode.md).

## Structured action transport (M4.8.4)

An optional pure ActionProtocol converts registered definitions into deterministic per-tool schema
branches and static instructions. LiteLLM sends response_format with no native tools, validates a
completed action and returns the same AgentResponse/ToolCallRequest contracts. LangGraph and
ToolExecutor retain orchestration and side-effect boundaries. Normalized history is independent of
wire strategy; private invocation records preserve actual prepared messages/schema/raw completion.

A request-local blocked-tool list makes invalid_arguments non-retryable; successful calls remain
repeatable. Engine automatic prefix caching is reused without application cache state. See
[configuration](constrained-tool-calling.md) and [verification](m484-verification.md).

Reasoning routing supports an optional ordered `RouterConfig.fallback_models` tuple. Each
model is tried once with the same routing contract and context; the first valid decision wins.
All failures preserve conservative thinking ON, cancellation aborts, and explicit reasoning
ON/OFF bypasses the chain. Existing records/configurations default to no secondary models.
`RoutingTrace.attempts` stores model, provider, status, sanitized failure category, duration and
usage. Studio exposes these under Router attempts. No new runtime or storage tables are used.

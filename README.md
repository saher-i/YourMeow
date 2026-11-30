# YourMeow

> Current routing: [Arch-Router through LM Studio](docs/arch-router.md). Earlier classifier defaults below are historical.
The Meow for your own Cat.

A model-agnostic framework for specialized voice agents. M1 provides configuration,
a base agent and replaceable asynchronous execution with an explicit offline mock.
Python 3.11+ is required. Pydantic v2 is the only runtime dependency.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python examples/minimal_agent.py
pytest
ruff check .
ruff format --check .
python -m build
```

```python
from yourmeow import YourMeow, AgentConfig, ModelConfig, MockBackend


class MyCat(YourMeow):
    def get_system_prompt(self) -> str:
        return "You help developers understand projects."


agent = MyCat(
    config=AgentConfig(name="MyCat", model=ModelConfig(provider="mock", name="echo")),
    backend=MockBackend(),
)
# Inside an async function:
# async with agent:
#     response = await agent.run("Hello")
#     async for event in agent.stream("Hello"):
#         print(event.delta, end="")
```

Override get_tools() to return ToolDefinition objects with JSON input schemas.
Public exports: YourMeow, AgentConfig, ModelConfig, Message, AgentResponse,
StreamEvent, ToolDefinition, ExecutionBackend, MockBackend.
Configuration validates at construction and rejects unknown fields. Subclass the
configuration models to add explicit settings. M2 adds an excluded SecretStr credential field and opt-in metadata logging; never put credentials in base URLs.

Each call is stateless. Streams emit text_delta events followed by one completed
event containing AgentResponse. Exceptions propagate. Backends are borrowed unless
owns_backend=True transfers cleanup responsibility. Close after active calls finish;
use contextlib.aclosing when abandoning a stream early.

Future milestones add LiteLLM, LangGraph, voice, tools, retrieval, sessions,
observability, a dashboard, MeowEval and downstream training workflows. None are
implemented in M1. Local builds only; no publishing automation.
See [architecture](docs/architecture.md).

## M2: LiteLLM connector

Use Python 3.13 for development (verified: 3.13.12, LiteLLM 1.106.12).
The tested optional constraint is `litellm>=1.106.3,<1.107`.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e '.[llm,dev]'
```

```python
from yourmeow import YourMeow, AgentConfig, ModelConfig, Message
from yourmeow.backends.litellm import LiteLLMBackend

agent = YourMeow(
    config=AgentConfig(
        name="Helper", model=ModelConfig(provider="ollama", name="qwen3:8b", request_timeout=120)
    ),
    backend=LiteLLMBackend(),
    owns_backend=True,
)
# In an async function:
# async with agent:
#     response = await agent.run("Hello", history=[Message(role="user", content="Earlier")])
#     async for event in agent.stream("Continue"):
#         if event.type == "text_delta":
#             print(event.delta, end="")
```

| Configuration provider | LiteLLM route | Default endpoint / credential |
| --- | --- | --- |
| ollama, ollama_chat | ollama_chat/model | http://localhost:11434 |
| lmstudio, lm_studio | lm_studio/model | http://localhost:1234/v1 |
| openai | openai/model | OPENAI_API_KEY |
| anthropic | anthropic/model | ANTHROPIC_API_KEY |
| gemini | gemini/model | GEMINI_API_KEY |
| Other LiteLLM provider ID | provider/model | LiteLLM provider-specific credentials |

Set `base_url` for custom endpoints. Model names may include the matching provider
prefix; do not use a conflicting provider prefix. Repository/model IDs containing
slashes are preserved. Other provider IDs are passed to LiteLLM for validation.
There is no automatic model or provider fallback.

Credentials can be passed as `ModelConfig(api_key=...)`; this field is SecretStr,
excluded from repr and serialization. Default cloud providers resolve the listed
environment variable without changing the environment. Local credentials are isolated;
a placeholder is used only for local routes. Base URLs reject userinfo and queries.
Do not put secrets in model identifiers, agent names, or endpoint paths.
LiteLLM's own application-wide callbacks/debug settings remain application-owned;
never enable payload logging for sensitive workloads.

`AgentResponse` adds `tool_calls`, `usage`, and `model`. ToolCallRequest carries ID,
name and validated JSON-object arguments. Invalid arguments raise
MalformedToolArgumentsError; no tools execute. TokenUsage fields remain None if absent.
Unknown finish reasons are preserved. Message supports tool_calls and tool_call_id for
explicit future orchestration. `run` and `stream` accept keyword-only `history`.
The caller owns history; YourMeow prepends the child system prompt and appends new input.

Streams emit text_delta, tool_call_delta (index/id_delta/name_delta/argument delta),
tool_call_completed, usage, and completed. Tool JSON is validated after accumulation.
Backends raise errors rather than emitting error events. No replay occurs after any
observable event. One retry is allowed by default for transient failures before output;
`max_retries=0` disables it (maximum 3). LiteLLM request retries are disabled.
Cancellation propagates and provider streams close in finally. Use aclosing on early exit.

Errors live in `yourmeow.llm.errors`: ConfigurationError, AuthenticationError,
ProviderUnavailableError, RequestTimeoutError, RateLimitError, CapabilityError,
InvalidResponseError, and MalformedToolArgumentsError under LLMError. Messages contain
no raw provider payload. Raw exception chaining is deliberately omitted because SDK
exceptions may contain credentials. Unsupported parameters are never silently dropped;
providers may reject model-specific tool/temperature support with configuration errors.

Pass `logger=logging.getLogger(...)` to opt into structured `llm_metadata` records
containing agent/provider/model, duration, TTFT, usage, finish reason and transport error
category. No prompts or arguments are logged by YourMeow. Logging is disabled by default.
LiteLLM owns shared HTTP pools; closing a backend prevents new requests but does not close
global pools used by other backends. Finish active requests before closing.

Default tests are offline. Opt into local tests explicitly:

```sh
YOURMEOW_LIVE=1 YOURMEOW_PROVIDER=lmstudio YOURMEOW_MODEL=liquid/lfm2.5-1.2b .venv/bin/pytest tests/test_llm.py -k live_local -q
YOURMEOW_LIVE=1 YOURMEOW_PROVIDER=ollama YOURMEOW_MODEL=qwen3:8b .venv/bin/pytest tests/test_llm.py -k live_local -q
```

Start your existing LM Studio server through its Developer screen, or run `ollama serve`
if Ollama and the desired model are already installed. YourMeow never starts servers or
downloads models. Tool compatibility depends on model and server version.

Provider conventions: [LiteLLM LM Studio](https://docs.litellm.ai/docs/providers/lm_studio),
[Ollama tools](https://docs.ollama.com/capabilities/tool-calling),
[LM Studio compatibility](https://lmstudio.ai/docs/developer/openai-compat).

The llm extra also includes mcp>=2.3,<3: LiteLLM 1.106 tool conversion imports MCP types even for ordinary function tools. No MCP server or tool execution is started. Verified mcp 2.3.0.

## M3: optional LangGraph runtime

```sh
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e '.[llm,runtime,dev]'
```

`ExecutionBackend` still performs one model completion. An injected `AgentRuntime`
performs a complete tool-assisted run. Without a runtime, existing `run`/`stream`
behavior is unchanged. With a runtime, `run` returns `RunResult` and `stream` yields
`RuntimeEvent`. The explicit return-type distinction prevents confusing model output
with successful agent completion.

```python
from yourmeow import YourMeow, AgentConfig, ModelConfig, MockBackend
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime import RuntimeConfig
from yourmeow.tools import tool


@tool
def add(a: float, b: float) -> dict:
    """Add two numbers."""
    return {"sum": a + b}


class Calculator(YourMeow):
    def get_tools(self):
        return [add]


agent = Calculator(
    config=AgentConfig(name="Calculator", model=ModelConfig(provider="mock", name="echo")),
    backend=MockBackend(),
    runtime=LangGraphRuntime(RuntimeConfig(max_model_calls=5)),
)
# Within async code: result = await agent.run("Hello")
# MockBackend echoes; use LiteLLMBackend for real model-selected tools.
```

Use `@tool` on annotated named-parameter sync/async functions, or explicitly construct
`ExecutableTool(definition, function, timeout=...)`. Schemas use JSON Schema Draft
2020-12 validation with no argument coercion; decorator schemas reject extra keys.
Callables receive JSON-native values, including dicts for nested model annotations;
reconstruct nested Pydantic objects explicitly if your function needs them. A plain
ToolDefinition remains usable as a description but has no executable implementation.
Only explicitly registered callable tools execute. Duplicate names are rejected.

Tools execute sequentially and are never retried. Results must be JSON-native scalars,
objects, arrays, or text; arbitrary objects, tuples, NaN and infinity are rejected.
Errors become sanitized ToolResults correlated by call ID so the model can correct
its request. Unknown tools and invalid inputs never execute. Tool failures reveal
only categories, not implementation exception text.

RuntimeConfig bounds model calls (10), total tool attempts (20), calls per turn (5),
total duration (60 seconds), and default tool timeout (10 seconds). A turn whose whole
tool batch exceeds available capacity is rejected before side effects. Tools are also
not started if no model invocation remains to interpret their results. Failed attempts
count toward limits. `RunResult.status` distinguishes completed, limit_exceeded, and
failed; never treat a limit result's last model response as a completed task.

Runtime events include run_started, model_started, model_completed (usage when present),
model_event, tool_requested, tool_started, tool_completed/tool_failed, final_response,
and run_completed/run_failed. Every event has a run/agent ID and execution counters;
tool events add IDs and durations. No automatic recording or payload logging is enabled.
`model_event` carries genuine incremental backend events, marked provisional: a streamed
turn may later request tools. Only final_response certifies final user-facing output.
A voice consumer must decide how to handle provisional output; no voice is implemented.
Explicit event/result payloads may contain conversation data and must be handled privately.

Cancellation raises CancelledError rather than returning a success result or emitting
a terminal event while the iterator is being closed. Underlying model streams are closed,
async tools are cancelled, and no further transition starts. Use contextlib.aclosing on
abandoned streams. Sync tools run with asyncio.to_thread: timeout/cancellation cannot
forcibly stop their underlying work. There is no rollback or automatic side-effect retry.
Runtime itself owns no backend resources; existing backend ownership rules apply.

See [runtime architecture](docs/runtime.md) and [custom graph example](examples/custom_graph.py).
Runtime dependencies remain optional; LangGraph brings its required langchain-core
infrastructure, but no LangChain model clients or agents are used.

## YourMeow Studio · M3.5

A minimal black-and-white browser workspace for any registered YourMeow agent, with
light/dark themes, temporary chats, model settings, actual tool cards and live run details.

```sh
pip install -e '.[llm,runtime,studio,dev]'
cd apps/studio
npm ci
npm run build
```

Register an external agent using `from yourmeow.studio import Studio`; the consumer owns
its factory, configuration, description and example prompts. Studio owns only UI/transport
and forwards execution to the existing runtime. The built UI can be served by the Python
host at http://127.0.0.1:8000; no Node backend, account or hosted service is required.

See [startup, registration, protocol and privacy](docs/studio.md). Temporary conversations
exist only for the current WebSocket connection; M4 adds opt-in saved sessions below.
Credentials remain server-owned. Do not expose
this trusted local development interface publicly. Base/mock installs still need no
Studio or frontend dependencies.

## M4 · optional sessions and execution recording

Install `pip install -e '.[llm,runtime,studio,sessions,dev]'` for the complete local stack.
Persistent recording is opt-in; the base package and existing direct/mock paths stay lightweight.
SessionService and SessionRecorder work independently of Studio. Memory/SQLite repositories,
full/metadata policies, structured model/tool traces, context restoration, JSON/JSONL exports,
read-only replay and explicit deletion/retention are available. Studio keeps its monochrome
layout and adds saved conversations, historical traces and recording controls.

See [sessions architecture and API](docs/sessions.md), [actual SQL schema](docs/sessions-schema.sql),
and the [M4 implementation and verification report](docs/m4-verification.md). Voice, persistent
LangGraph checkpointing, automatic workflow resumption, evaluation and training remain future work.

## M4.5 · Preference Lab

Studio's **Preferences** workspace compares two model-only responses from identical recorded
invocation inputs or custom prompts. Configure each candidate, inspect proposed tools without
executing them, save/edit blind human preferences, and export native or eligible text-only
DPO JSONL. Datasets share M4's SQLite connection, writer lease and safe schema migration.
Persistent collection is explicit; metadata-only/redacted sources are ineligible. No new
dependency extra, automated judge or training dependency is introduced.

Use the existing `.[llm,runtime,studio,sessions,dev]` installation and launch Studio with
`--session-db`. See [Preference Lab and Python API](docs/preferences.md), the independent
[programmatic example](examples/preferences.py), and the [M4.5 verification report](docs/m45-verification.md)
for actual tests, live model outputs, screenshots and startup instructions.

Run details now groups model invocations and tool executions. Expand a model call to inspect
retained ordered inputs, schemas, normalized outputs, correlations, observed control flow
and metrics. Full/metadata/off privacy still applies; Raw events remains available.
See [reliability and invocation inspection](docs/reliability-observability.md).

For the reasoning behind these boundaries, observed model failures, benchmarks and interview
questions, read the living [engineering lessons](docs/engineering-lessons.md). Future meaningful
failures and architectural decisions should add evidence there, preserving earlier context.

### Inference profiling (M4.6)

See [profiling API and controls](docs/inference-optimization.md) and the [measured benchmark report](docs/inference-benchmark-report.md). Memory sampling is optional: `pip install ".[llm,inference]"`. Studio exposes supported thinking controls without changing provider defaults.

### Controlled invocation replay (M4.7.1)

The phase-control implementation is archived, not part of active development. Historical evidence remains in [the M4.6.1 report](docs/adaptive-reasoning-benchmark-report.md). Stable model allowlists, inference metrics and unusable-completion handling remain active. See [the controlled invocation replay evaluation](docs/offline-reasoning-evaluation-report.md); no adaptive policy is enabled.

### Optional PlanCat

[PlanCat](docs/plancat.md) adds one upfront, model-only planning call and request-scoped
Adaptive / Always ON / Always OFF executor reasoning. It reuses the existing backend,
LangGraph loop, recording and Studio. Generic agents remain opt-in; NegoCat originally enabled PlanCat by default in M4.8.
M4.8.1 makes PlanCat opt-in and enables the independent Reasoning Router instead. [Verification and limitations](docs/plancat-verification.md).

NegoCat now defaults to a Qwen planner with independent thinking OFF; Liquid remains selectable. [Actual two-case verification](docs/qwen-planner-verification.md).

### M4.8.1: optional Reasoning Router

The [Reasoning Router](docs/reasoning-router.md) selects request-scoped executor thinking once
in Adaptive mode. Explicit ON/OFF skips router inference; failure requests ON. PlanCat remains
independent and opt-in. NegoCat's current defaults are Liquid router ON, Qwen PlanCat OFF,
Qwen executor Adaptive. [Actual smoke evidence and limitations](docs/reasoning-router-verification.md).


### LM Studio reasoning routing

NegoCat now uses Arch-Router 1.5B Q4_K_M through the existing LiteLLM/LM Studio path,
Qwen Adaptive execution and PlanCat OFF. The Python/Transformers classifier implementation,
optional extra and Studio controls have been removed. Historical measurements remain available.
See [current guide](docs/arch-router.md) and [actual verification](docs/arch-router-verification.md).

## NegoCat call simulation (M4.8.3)

Studio now supports consumer-owned modes, private setup schemas and session-state panels.
NegoCat registers Advisor and Negotiator without adding negotiation rules to the framework.
See [setup, lifecycle and privacy](docs/negotiator-mode.md) and [actual verification](docs/m483-verification.md).

## Optional constrained tool actions (M4.8.4)

`ModelConfig(tool_calling="structured", ...)` uses a JSON Schema action adapter with the existing
LangGraph runtime. Native remains the default. Invalid arguments are non-retryable per user request.
See [configuration and safety semantics](docs/constrained-tool-calling.md),
[actual verification and known thinking-ON limitation](docs/m484-verification.md), and
[automatic prefix-cache evidence](docs/m484-task3.md). No custom KV cache was introduced.


Structured calling now uses a [simple JSON envelope plus exact local tool validation](docs/constrained-tool-calling.md).
The optional `mlxserve` provider reuses existing MLX files; native and LM Studio defaults remain unchanged.
See [v2 verification and limitations](docs/structured-envelope-verification.md).

Structured conversational text now [streams as a labelled provisional draft](docs/streaming-verification.md), while tool actions still wait for complete validation.

### Reviewed response caching

[CacheCat](docs/cachecat.md) provides opt-in exact reviewed replies, local Qdrant semantic
shadow lookup, an optional off-path JudgeCat verifier, and separate delayed acknowledgment
events. It reuses the existing runtime, recording and Studio trace. See the
[implementation and verification report](docs/cachecat-implementation-report.md).

[Contextual acknowledgments and three live simulations](docs/contextual-acknowledgements-report.md)
document authored BGE-based filler selection, measured latency and remaining executor grounding failures.

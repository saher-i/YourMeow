# M3 runtime architecture

```mermaid
flowchart TD
    Child[Child agent] --> Facade[YourMeow]
    Facade -->|runtime omitted| Backend[ExecutionBackend]
    Facade --> Runtime[LangGraphRuntime]
    Runtime --> Model[Model node]
    Model --> Backend
    Model --> Route{Tool calls?}
    Route -->|yes and within limits| Tools[Tool node]
    Tools --> Registry[ToolRegistry + ToolExecutor]
    Tools --> Model
    Route -->|no or terminal limit| End[END]
    Backend --> LiteLLM[LiteLLMBackend or MockBackend]
```

AgentRuntime is a protocol independent of LangGraph and providers. LangGraphRuntime
builds a fresh native StateGraph per invocation, closes over injected dependencies,
and uses conditional edges for model/tool control flow. It contains no second manual
agent loop. Config, backend and callable registry never enter graph state.

AgentState holds ordered Message objects, the latest response, invocation/attempt
counts and status. Fields use LangGraph replacement semantics: nodes return fresh full
message lists, not append reducers plus full lists. This prevents duplicate accumulation.
Input messages are deep-copied per execution. Intermediate responses are captured in
assistant messages with original call IDs; tool results are role=tool messages, never
user messages. No state is persisted. Callers own history and can use RunResult.messages
for the next turn, avoiding re-adding the initial system prompt.

ToolRegistry is run-local, rejects duplicate names, exposes provider schemas separately
from executable functions, and resolves only exact names. Decorator-generated schemas
use Pydantic; Draft202012Validator validates untrusted input. ToolExecutor validates
before invoking, runs sync tools in threads, awaits async tools, applies timeouts,
validates output and returns categorized ToolResults. The runtime never retries tools.
Model-level retries remain the backend's responsibility.

A run has explicit limits plus a defensive LangGraph recursion limit. Exceeding a batch
limit starts no tool in that batch; exhausting model capacity starts no side effects
that cannot be followed by a model turn. Total-duration limits interrupt async execution.
A synchronous thread may continue after cancellation; applications must choose safe
functions and their side-effect policy. Cancellation propagates; normal provider/graph
errors produce sanitized failed RunResults. Schema/registration errors before graph
execution raise to the developer. Results include explicit conversation data; ordinary
runtime events exclude tool inputs/results except nested model events and final results.
No credentials are in state, no persistence or tracing service is installed.

## Native graph extension and retrieval boundary

Override `LangGraphRuntime.build_graph(model_node, tool_node, route)` and return an
uncompiled StateGraph. Injected nodes enforce default limits and use normalized models;
custom nodes can precede/follow them and native conditional transitions can replace the
default edges. Subclass AgentState to add workflow fields. Preserve its required state
and respect status=limit_exceeded/failed in custom routing. Custom nodes should emit
custom RuntimeEvents via get_stream_writer if their transitions need observation.
They share the total execution deadline and defensive recursion limit.

`examples/custom_graph.py` adds a context node and a domain state field using native
LangGraph APIs. It is the M3 retrieval insertion point: replace the context literal
with caller-provided retrieval later. No vector store, ingestion, embeddings, or RAG
abstraction is needed now. The custom graph path is tested through actual execution.

M3 keeps direct execution intact. Injecting runtime changes the explicit result contract
from AgentResponse/StreamEvent to RunResult/RuntimeEvent. Backend protocol and provider
conversion remain unchanged. M4 can subscribe to events and record RunResult/messages
without modifying model connectivity or graph nodes. Backend lifecycle remains managed
by the agent's owns_backend setting; runtime objects have no global registry or state.

EvaClaw's graph/state/registry, bootstrap, prompt assembly and async loop boundaries
were architectural references. Its routing, computer-use services, persistence,
application logging and global services were not adopted. No source was copied.
Official APIs reviewed: https://docs.langchain.com/oss/python/langgraph/streaming and
https://docs.langchain.com/oss/python/langgraph/graph-api-state.

## Optional recording observer (M4)

`ExecutionContext(run_id, observer)` is a backward-compatible keyword on runtime-equipped
`agent.run/stream` and LangGraphRuntime. The observer is awaited for both paths and receives
normalized model_started inputs/schemas, model_completed response/duration/TTFT, and existing
tool/lifecycle events with event IDs and UTC timestamps. Private model input instrumentation
is enabled only for an observer and excluded from ordinary Studio WebSocket projections.
SessionService supplies the context and handles cancellation/finalization; no SQL was added
to graph nodes, backends or ToolExecutor. See [sessions](sessions.md).

### Empty budget-exhausted response recovery

`RuntimeConfig(max_empty_response_retries=1)` permits one additional model invocation per
user request when final content and raw content are empty, there are no normalized tool calls,
and reported completion-token usage reaches the configured output budget. Default is zero.
Malformed or partially generated actions are not retried. The thinking mode, token budget,
messages and tools are unchanged. Both invocations pass through normal recording and usage
accounting; `model_retry` records the reason. No failed empty assistant message enters context.
The original deadline, cancellation and model-call limit still apply. Already-executed tools
are not repeated. This is a bounded recovery attempt, not a guarantee of a usable completion.

### Total model-call deadline and shared recovery

`RuntimeConfig.model_timeout_seconds` is an optional total backend invocation deadline, including
all streamed chunks; streaming activity does not reset it. Default is None. NegoCat currently sets
90 seconds provisionally, independently of its backend's 180-second request timeout and 300-second
whole-turn deadline. The generic framework does not choose a hardware-dependent default.

`max_model_timeout_retries=1` enables one same-settings recovery attempt for a timeout. It shares
one per-turn allowance with `max_empty_response_retries`: enabling both does not permit two retries.
The next attempt keeps the exact messages, tools, token budget and thinking configuration. There
must be enough overall time remaining for the configured model-call limit, and model-call limits
still apply. User cancellation or the overall deadline stops execution, rather than initiating retry.
A retry never reruns completed tools. Server-side cancellation remains best-effort.

Each timeout emits `model_failed` with sanitized error `model_timeout`, followed by `model_retry`
only if recovery will occur. Recorded failed invocations have no fabricated assistant response or
usage. If recovery succeeds, the earlier failed invocation remains visible. If the shared allowance
is exhausted, the run ends failed with model_timeout. Runtime defaults keep existing behavior opt-in.

# Architecture

Dependency direction: NegoCat → YourMeow. No framework module imports child agents.
Children own identity, prompts, tools and model selection. The base facade owns
message assembly and delegates execution through an injected ExecutionBackend.

AgentConfig contains identity and ModelConfig. Pydantic validates these frozen models;
each agent deep-copies its config, including subclass fields. Mutable subclass fields
are isolated, although frozen models do not recursively freeze containers. Authentication
belongs to backend construction; no credentials are accepted by the default config.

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

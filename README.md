# YourMeow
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

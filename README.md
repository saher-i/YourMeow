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
configuration models to add explicit settings. The framework has no credential
fields or logging; keep credentials in backend construction, never in base URLs.

Each call is stateless. Streams emit text_delta events followed by one completed
event containing AgentResponse. Exceptions propagate. Backends are borrowed unless
owns_backend=True transfers cleanup responsibility. Close after active calls finish;
use contextlib.aclosing when abandoning a stream early.

Future milestones add LiteLLM, LangGraph, voice, tools, retrieval, sessions,
observability, a dashboard, MeowEval and downstream training workflows. None are
implemented in M1. Local builds only; no publishing automation.
See [architecture](docs/architecture.md).

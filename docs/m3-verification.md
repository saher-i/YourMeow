# M3 implementation and verification — 2026-11-25

## Delivered architecture

```text
Child agent → YourMeow → optional AgentRuntime → LangGraphRuntime
                           │                       ├─ ExecutionBackend → LiteLLM / mock
                           │                       └─ ToolRegistry → ToolExecutor
                           └─ omitted: existing direct backend path

START → model → [no tools] → END
           └─ [tools, within limits] → tools → model
           └─ [terminal limit/failure] → END
```

State holds ordered Message objects, latest AgentResponse, model/tool counters and
status. Updates replace full message lists; there are no append reducers receiving
full lists. Config/credentials/backends/callables are excluded from graph state.
Each execution compiles a fresh native StateGraph with isolated state and run ID.

Public API:

```python
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.runtime import RuntimeConfig
from yourmeow.runtime.graph import LangGraphRuntime
from negocat import NegoCat  # consumer repository, never imported by YourMeow

agent = NegoCat(
    backend=LiteLLMBackend(),
    runtime=LangGraphRuntime(RuntimeConfig(max_model_calls=5)),
    owns_backend=True,
)
# Supply config=AgentConfig(...) to select the desired model/provider.
# Within async code:
# async with agent:
#     result = await agent.run("Calculate bill savings")
#     assert result.status == "completed"
```

ExecutableTool separates callable implementation from ToolDefinition. `@tool` generates
schemas from annotated named parameters; explicit ExecutableTool construction supports
hand-written schemas/timeouts. Draft 2020-12 JSON Schema validates without coercion.
Arguments are copied before invocation. Exact-name run-local registries reject duplicate
names. Async tools are awaited, sync tools run in worker threads, and all tools execute
sequentially without retries. Results are JSON-native and correlated with original IDs.
Validation/unknown-tool/timeout/implementation/output failures produce sanitized results
for bounded model recovery.

Events: run_started → model_started → provisional model_event deltas → model_completed
→ tool_requested → tool_started → tool_completed/tool_failed → model_started … →
final_response → run_completed. Failures/limits end with run_failed and explicit status.
Usage is emitted when available. Events include run/agent IDs, node names, counters,
tool IDs and tool duration. No automatic recording or prompt logging was introduced.

## Files

YourMeow added:

- yourmeow/runtime/__init__.py, models.py, graph.py
- yourmeow/tools/__init__.py, registry.py, executor.py
- tests/test_runtime.py
- examples/custom_graph.py
- docs/runtime.md, docs/m3-verification.md

YourMeow modified:

- yourmeow/core/agent.py (optional runtime injection and direct schema conversion)
- pyproject.toml (runtime extra)
- README.md, docs/architecture.md
- .github/workflows/ci.yml (base, llm, runtime, combined extras on 3.11/3.13)
- .gitignore (repository-local verification environment variants)

NegoCat added:

- negocat/tools.py
- examples/verify_runtime.py
- tests/test_tools.py

NegoCat modified:

- negocat/agent.py (optional runtime and executable tool extension)
- examples/chat.py (--runtime, complete protocol history)
- pyproject.toml, README.md, .gitignore

M1/M2 examples and direct execution remain available. No commit, push, tag, release,
publication, model download, or cloud request was performed.

## Actual verification

Persistent local environments: Python 3.13.12 and Python 3.11.15.
Verified versions: LangGraph 1.2.24, LiteLLM 1.106.12, jsonschema 4.26.0,
Pydantic 2.14.4. Optional runtime constraints: langgraph>=1.2.24,<1.3 and
jsonschema>=4.23,<5. LangGraph brings required langchain-core infrastructure;
no LangChain model clients or prebuilt agent runtime are used.

Executed default suites on both Python versions:

```text
YourMeow: 58 passed, 1 skipped
NegoCat: 6 passed
```

The skip is the existing opt-in live-provider test. Runtime coverage includes text-only
mock execution, multiple calls and consecutive rounds, recovery errors, exact message/ID
protocol, independent concurrent state, custom graph nodes/state, model/tool/batch/time
limits, invalid outputs, sync/async tools, no retry on tool timeout, cancellation during
streaming and async tools, and proof that a later tool does not start after cancellation.

Final wheel environment:

```text
58 passed, 1 skipped
6 passed
No broken requirements found.
```

Dependency isolation checks:

```text
BASE: mock import succeeds without LangGraph or LiteLLM
8 passed, 2 skipped
Runtime wheel without LiteLLM
30 passed, 1 skipped
```

The base-only, runtime-only and full wheel checks used the final build.

Lint/format:

```text
All checks passed!
39 files already formatted
```

Both git diff --check commands passed. Both local source and wheel builds succeeded:

```text
Successfully built yourmeow-0.1.0.tar.gz and yourmeow-0.1.0-py3-none-any.whl
Successfully built negocat-0.1.0.tar.gz and negocat-0.1.0-py3-none-any.whl
```

A macOS environment issue recurred on Python 3.11: generated editable .pth files had
UF_HIDDEN set and Python skipped them. Clearing their hidden flags restored imports;
no sys.path or cross-repository import workaround was added. Remote GitHub Actions
has not been run; local verification covers 3.11 and 3.13.

## Live LM Studio evidence

Endpoint http://127.0.0.1:1234/v1, model liquid/lfm2.5-1.2b.
The final installed-wheel demonstration produced:

```text
MODE run
MODEL_REQUEST 1 roles=['system', 'user']
EXECUTED {"monthly_savings": 25, "annual_savings": 300}
MODEL_REQUEST 2 roles=['system', 'user', 'assistant', 'tool']
TOOL_MESSAGE 226101283 {"tool_call_id":"226101283","tool_name":"calculate_savings","success":true,"output":{"monthly_savings":25,"annual_savings":300},"error":null}
RESULT completed model_calls=2 tool_calls=1
MODE stream
MODEL_REQUEST 1 roles=['system', 'user']
EXECUTED {"monthly_savings": 25, "annual_savings": 300}
MODEL_REQUEST 2 roles=['system', 'user', 'assistant', 'tool']
TOOL_MESSAGE 904435007 {"tool_call_id":"904435007","tool_name":"calculate_savings","success":true,"output":{"monthly_savings":25,"annual_savings":300},"error":null}
RESULT completed model_calls=2 tool_calls=1
```

In both modes the final model text began: “Your monthly savings would be $25, and your
annual savings would be $300.” Instrumentation asserted actual callable output and the
matching assistant/tool ID in the second request. No final sentence was hardcoded.

A separate multi-call attempt succeeded in both modes with two calls and two model
invocations. Actual outputs were $25/month and $300/year for 90→65, and $20/month and
$240/year for 90→70. The second model request contained both correlated tool results.
The model summarized both results successfully. No retry-until-success loop was used.
Interactive --runtime chat and the offline --runtime --mock mode were also executed.

## Decisions, limits and remaining verification

- AgentRuntime is separate from ExecutionBackend, rather than masquerading as a model
  backend. Optional injection changes the explicitly documented result type to RunResult
  and RuntimeEvent; direct mode retains AgentResponse and StreamEvent.
- Closely related contracts are grouped in runtime/models.py and tool registration/
  decorators in tools/registry.py, avoiding empty or trivial modules.
- Custom graph composition is a native build_graph override with documented injectable
  nodes and route. examples/custom_graph.py demonstrates a context/retrieval insertion
  point and custom state. No RAG subsystem was added.
- A whole tool batch is rejected before effects if it exceeds capacity or has no remaining
  model turn to interpret results. Limits never report successful completion.
- Cancellation propagates CancelledError, closes provider streams and stops transitions;
  it does not fabricate a terminal event after iterator closure. Client cancellation is
  unit-tested. Server-side generation termination has not been independently measured.
- Sync thread cancellation cannot stop underlying work. No rollback or tool retry exists.
- All streamed model text is provisional until a completed turn is known. The interactive
  CLI displays only the certified final answer; runtime subscribers can consume deltas.
- Explicit results/history contain conversation/tool data; consumers must protect those
  payloads. Runtime does not persist or log them by default.
- Ollama/cloud execution was not live-verified in M3. The small LM Studio model passed
  these arithmetic tasks; broader planning and negotiation ability is not established.
- Durable sessions, checkpointing, replay, full RAG, voice and multi-agent execution
  remain out of scope. No EvaClaw source was copied.

## Run commands

From YourMeow:

```sh
source .venv/bin/activate
pip install -e '.[llm,runtime,dev]'
python -m pytest -q
ruff check .
ruff format --check .
python -m build
python examples/custom_graph.py
```

From NegoCat, with the existing LM Studio server running:

```sh
source .venv/bin/activate
pip install -e '../YourMeow[llm,runtime]' -e '.[dev]'
python -m pytest -q
python examples/verify_runtime.py --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
python examples/verify_runtime.py --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1 --multi
python examples/chat.py --runtime --provider lmstudio --model liquid/lfm2.5-1.2b --base-url http://127.0.0.1:1234/v1
python examples/demo.py
```

M4 should add opt-in session recording using run IDs/events/results, explicit retention
and redaction, interrupted-run semantics and trace correlation. Keep provider connectors,
tool execution and graph orchestration separate from storage and recording policy.

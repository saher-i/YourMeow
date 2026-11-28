# PlanCat: upfront planning and request-scoped reasoning

**Current NegoCat defaults changed in M4.8.1:** PlanCat is now OFF and the independent
Reasoning Router is ON. Use `--planner` to opt in. See [current launch/configuration guide](reasoning-router.md).
The original M4.8 verification and default-change reports remain historical evidence.

PlanCat is an optional, domain-independent model-only advisor. It runs once per user-request execution, before the existing LangGraph model/tools loop. It does not execute tools or synthesize the final answer. It is not the archived phased runtime and introduces no control tools.

```mermaid
flowchart TD
    U[User request and structured history] --> P[PlanCat: one model-only request]
    P --> V[Validate bounded PlanDecision]
    V --> C[Request-scoped executor configuration and advisory context]
    C --> M[Existing model node]
    M -->|tool requests| T[Existing validated sequential tools]
    T --> M
    M -->|final answer or failure| E[End]
    P -. planning events .-> R[Existing SessionRecorder]
    M -. invocation events .-> R
    R --> S[Existing session repository and Studio trace]
```

## Configuration and API

No new dependency group is required. Planning contracts require only the base package; execution uses the existing `llm` and `runtime` extras. Studio and recording retain their existing extras.

```python
from yourmeow import AgentConfig, ModelConfig, YourMeow
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.planning import PlanCat, PlanningConfig
from yourmeow.runtime.graph import LangGraphRuntime

options = PlanningConfig(
    enabled=True,
    reasoning_mode="adaptive",  # also "on" or "off"
    model=ModelConfig(
        provider="lmstudio",
        name="YOUR_PLANNER_MODEL",
        base_url="http://127.0.0.1:1234/v1",
        temperature=0,
        max_tokens=1024,
        request_timeout=30,
    ),
    timeout_seconds=30,
)
runtime = LangGraphRuntime(
    planner=PlanCat(LiteLLMBackend(max_retries=0), owns_backend=True),
    planning=options,
)
agent = YourMeow(
    config=AgentConfig(name="Any agent", model=executor_model),
    backend=LiteLLMBackend(max_retries=0),
    runtime=runtime,
    owns_backend=True,
    owns_runtime=True,
)
# await agent.run(...), or consume agent.stream(...); await agent.aclose().
```

`executor_model` is the consumer's normal `ModelConfig`. The generic framework supplies neither planner nor executor model names. With no `planning` configuration the old runtime path is preserved. `PlanningConfig(enabled=False, reasoning_mode="adaptive", ...)` is rejected; disabled planning uses explicit ON/OFF. A low-level agent without a runtime continues to make direct completions without planning.

An injected PlanCat backend is borrowed unless `owns_backend=True`. An agent closes its runtime only when `owns_runtime=True`; callers must finish/cancel active executions before closing it. `runtime.with_planning(options)` copies settings while retaining custom native graph subclasses and the injected planner backend. It does not mutate a shared runtime.

### Reasoning precedence

| Configuration | Executor request |
|---|---|
| Enabled + Adaptive + valid decision | Planner's validated ON/OFF recommendation |
| Enabled + Adaptive + invalid JSON/schema, empty/truncated response, timeout, unavailable planner, other planner error | Thinking ON, with a recorded fallback category |
| Enabled + Always ON/OFF | Explicit setting; planner checklist remains advisory |
| Disabled + Always ON/OFF | Explicit setting; zero planner requests |
| Cancellation or overall deadline exhausted during planning | No executor request; cancellation propagates or run ends at its limit |

Fallback ON is the explicit follow-up product decision, not evidence that ON is universally better. There is no retry or automatic token expansion. If the executor/provider cannot honor requested ON, it fails clearly rather than silently changing to OFF. Custom backends control their own retry policy; NegoCat's planner uses `LiteLLMBackend(max_retries=0)`.

The executor receives a deep configuration copy for this execution. Neither its shared backend nor the agent's configuration changes. One advisory system message is added only at the model request boundary; it is not added to graph messages or saved active conversation context. Actual user instructions and actual tool results take precedence. Older plans do not accumulate across turns.

## Structured output and safety

`PlanDecision` validates `complexity`, `thinking`, `justification`, `checklist`, `constraints`, and `missing_information`. Strings are bounded; checklist/constraint/missing-information lists are bounded; unknown keys and incorrect types are rejected. The checklist is guidance, not a state machine or proof of completion.

For LM Studio, the existing LiteLLM backend optionally sends `response_format.type=json_schema` through its model-only `run_structured` extension. [LM Studio documents JSON Schema support for both GGUF and MLX engines](https://github.com/lmstudio-ai/docs/blob/main/1_developer/3_openai-compat/structured-output.md). Other backends can implement `supports_structured_output(model)` and `run_structured(config=..., messages=..., schema=...)`; otherwise PlanCat requests JSON in the prompt and validates it afterward. Unsupported providers are never silently sent a schema parameter. The required `ExecutionBackend` protocol remains unchanged.

Available domain tools are serialized as data in the planner input, never supplied as executable tools. Ordinary planner calls receive `tools=()`; structured calls also provide no domain tools. A proposed tool call from the planner is invalid and produces fallback. Model calls, tool execution, validation, limits, and cancellation inside the executor remain the existing LangGraph implementation.

Schema validity does **not** establish correct complexity assessment, grounded constraints or useful routing. The live Liquid smoke test returned valid but irrelevant bill questions for a greeting and marked already-supplied calculation arguments as missing. These outputs were preserved; no semantic filter or corrective router was added.

## Recording and Studio

Studio registration accepts separate `planning=options` metadata. Its existing factory must return an agent with a configured planning-capable runtime. Planning settings in `send_message.planning` apply to the next run. Planner model discovery uses `role="planner"`; executor allowlists do not filter the planner catalogue. Optional consumer-supplied `planner_models` registration metadata supplies independent model/inference presets without framework model-name logic. Choosing Liquid clears Qwen's thinking setting; choosing Qwen restores the planner OFF preset. Planner credentials remain on the server and are forwarded only to their registered provider/endpoint.

Events add `planner_started` and `planner_completed` with the same run ID as the executor. Planner model calls do not increment executor invocation numbers or tool counts. `Run.planning` retains the planning trace inside the existing versioned JSON run payload; no new SQL table, writer, or migration is required. Old runs default to no planning trace.

- **Full:** retains the validated plan, normalized visible planner output, requested config, prompt fingerprint, metrics, status and fallback reason after existing redaction. Executor input records contain the actual advisory context sent to the model.
- **Metadata:** removes decision and raw output, retains content-free planner configuration/status/metrics and requested executor thinking. No removed content is reconstructed.
- **Off:** permitted live structured decisions are displayed; no session is persisted. Private raw planner output is excluded from ordinary Studio transport in all modes.

Planner API keys join recorder redaction secrets. Normalized visible output is distinct from provider-hidden reasoning, which is not retained. Full-recording exports and historical replay include the retained trace; inspection never calls a model or tools. Recovery marks unfinished planning summaries interrupted/cancelled alongside the existing run lifecycle.

The run deadline covers planning, validation/preflight and the existing graph. Planner latency is shown separately; recorded run duration and Studio elapsed time include planning. Run-level usage/counts remain **executor-only**; planner usage is shown separately to avoid changing existing aggregation semantics. Server-side load/queue timing is not inferred from client latency.

## NegoCat manual testing

NegoCat now defaults to Qwen `qwen/qwen3.5-9b` for both planning and execution, enabled planning and Adaptive executor reasoning. Planner thinking is explicitly OFF and remains independent of the executor recommendation. Liquid `liquid/lfm2.5-1.2b` remains a selectable comparison preset. Qwen retains 4096 output tokens, 180-second request timeout and a 300-second run deadline. Planner defaults are 1024 output tokens and a 30-second deadline. The fallback/low-level explicit baseline remains OFF; Adaptive failure now explicitly requests ON.

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
```

Open **http://127.0.0.1:8000**. Stop/restart an older Studio process to load updated Python code. This command uses your real database only when you choose it; verification uses a separate `/private/tmp` database. New chats remain temporary unless recording is selected. To keep verification separate, use `--session-db /private/tmp/my-plancat-test.sqlite3 --port 8028`.

Use Settings → PlanCat and Executor reasoning to select the five configurations. Equivalent launch commands:

```bash
python examples/studio.py                              # enabled + Adaptive
python examples/studio.py --thinking on                # enabled + Always ON
python examples/studio.py --thinking off               # enabled + Always OFF
python examples/studio.py --no-planner --thinking on    # disabled + Always ON
python examples/studio.py --no-planner --thinking off   # disabled + Always OFF
```

Add `--session-db ...` to any command for opt-in saved sessions. `--planner-model` and `--planner-base-url` configure the planner independently. `--planner-thinking on|off` explicitly overrides planner thinking without changing executor policy. For Liquid comparison use `--planner-model liquid/lfm2.5-1.2b` with no planner-thinking flag. Executor selection remains Qwen-only. `--mock` is an explicitly offline preview with planning disabled. For a recorded terminal conversation: `python examples/chat.py --runtime --recording full`; `--thinking on|off` and `--no-planner` are also supported.

Suggested manual prompts:

1. `Hello.` — inspect whether a needless checklist is generated.
2. `Use calculate_savings with current_bill=90 and target_bill=65.`
3. `My monthly phone bill is $75.` — no target or calculation request established.
4. `Compare a $65 monthly offer with a $100 upfront fee and 24-month contract against a $75 offer with no fee and a 12-month contract. My current bill is $100. My monthly budget is $80 and I cannot commit beyond 12 months. Explain which offer is eligible and its first-year cost.`
5. Follow up: `Correction: my budget is now $70. Do not reuse the previous budget.`

Open Run details → PlanCat for complexity, recommendation, policy override, applied thinking, advisory checklist, constraints, missing information, timing, tokens and fallback. Executor cards show tool requests/results and actual invocation inputs. With **Full** recording, refresh and reopen the historical trace. Checklist items are not rendered as completed.

See [verification](plancat-verification.md) for actual results and remaining limitations. Future embedding-based reasoning routing is discussed in the [interview notes](engineering-lessons.md#embedding-based-adaptive-reasoning-routing-future-research).

See [Qwen planner verification](qwen-planner-verification.md) for the subsequent default change, actual plans, timings, token usage and single-instance observations.

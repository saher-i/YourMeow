# Arch-Router through LM Studio

NegoCat defaults to **Arch-Router 1.5B Q4_K_M → Qwen 3.5 9B Adaptive**, with PlanCat OFF.
Routing inference runs in LM Studio's loaded GGUF engine through the existing LiteLLM backend.
There is no Python/Torch classifier, classifier worker, model cache or classifier dependency extra.
[Actual results and limitations](arch-router-verification.md) are separate from intended behavior.

```mermaid
flowchart TD
    U[User request and history] --> O{Explicit Always ON/OFF?}
    O -->|Yes: bypass routing| E[Existing Qwen LangGraph loop]
    O -->|Adaptive| R[ReasoningRouter / LiteLLM]
    R --> L[Arch-Router GGUF in LM Studio]
    L --> V[Strict named-route validation]
    V --> P[Optional independent PlanCat]
    V --> E
    P --> E
    E --> T[Registered tools / next model calls]
    T --> E
    E --> S[Existing RuntimeEvents / SessionRecorder / Studio]
```

## Start chat

With LM Studio's server running, and the router and executor available:

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
```

Open **http://127.0.0.1:8000**. Persistent recording remains opt-in per new chat.
Default router API identifier on this machine: `arch-router-1.5b.gguf`.
Its downloaded file is:

```text
/Users/kitty333/.lmstudio/models/katanemo/Arch-Router-1.5B.gguf/Arch-Router-1.5B-Q4_K_M.gguf
```

No extra installation is needed on the verified development environments; current local wheels are
installed. On another checkout, build/install YourMeow with its existing `llm,runtime,studio,sessions`
extras, then install NegoCat. No `classifier` extra exists anymore. Model acquisition/loading belongs
to LM Studio, not startup code. No server is started, model downloaded or persistent engine setting
changed by this Python command.

Overrides, run separately:

```bash
python examples/studio.py --thinking off       # skip router; executor OFF
python examples/studio.py --thinking on        # skip router; executor ON
python examples/studio.py --no-router          # configured executor mode (default OFF)
python examples/studio.py --planner            # optional advisory planning, still independent
python examples/studio.py --no-router --planner # existing PlanCat-based Adaptive behavior
python examples/studio.py --router-model YOUR_LOADED_ID --router-base-url http://127.0.0.1:1234/v1
python examples/chat.py --runtime
```

An alternative router ID must use its matching output format; NegoCat recognizes its verified default
Arch identifier as named routes. For other aliases, set `route_format='named_routes'` in Python or
choose **Named routes** in Studio. Arbitrary models are not silently assumed to follow Arch's format.
No fallback model is selected if the configured model is unavailable.

## Public configuration

The generic framework remains model-agnostic. Its default boolean contract remains compatible with
existing generative consumers; named routes are an optional format on the same ReasoningRouter.

```python
from yourmeow import ModelConfig
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.planning import PlanningConfig, ReasoningRouter, RouterConfig
from yourmeow.runtime.graph import LangGraphRuntime

router_config = RouterConfig(
    enabled=True,
    route_format="named_routes",
    model=ModelConfig(
        provider="lmstudio",
        name="arch-router-1.5b.gguf",
        base_url="http://127.0.0.1:1234/v1",
        temperature=0,
        max_tokens=32,
        request_timeout=15,
    ),
    timeout_seconds=15,
)
router = ReasoningRouter(LiteLLMBackend(max_retries=0), owns_backend=True)
planning = PlanningConfig(
    enabled=False,  # PlanCat, not the router
    reasoning_mode="adaptive",
    router=router_config,
    model=ModelConfig(provider="mock", name="unused-planner"),
)
runtime = LangGraphRuntime(router=router, planning=planning)
# Inject runtime into any YourMeow agent. Close owned runtime/backend resources afterward.
```

`thinking_on_description` and `thinking_off_description` are short, validated, consumer-overridable
route descriptions. The framework does no keyword/regex classification. NegoCat's router/executor
model defaults live only in NegoCat; YourMeow never imports it.

## Prompt, decisions and failure behavior

The named-route input uses route descriptions in `<routes>` and ordered conversation data in
`<conversation>`, following the model's documented interface pattern. The prompt wording is original
framework code. System/developer agent messages and tool-schema payloads are omitted as before;
previous user/assistant/tool messages and actual retained results remain ordered context.
No summarizer, artificial planning control tool or new agent loop is introduced.

Native JSON Schema-constrained output requests a single `route` enum:

- `thinking_off` → normalized `requires_thinking=False` → executor OFF.
- `thinking_on` → normalized `requires_thinking=True` → executor ON.
- `other` → visible `unmatched_route` fallback → executor ON in Adaptive.

Unknown labels, extra fields, wrong JSON shape, empty/truncated output, unexpected tool proposals,
timeouts and provider errors all produce sanitized fallback traces and conservatively request ON.
No silent retry or automatic model substitution occurs. Cancellation stops execution without fallback.
Explicit ON/OFF bypasses the router. PlanCat, if explicitly enabled, still runs once independently;
its failure conservatively selects ON in Adaptive. The selected executor mode is copied per request
and remains fixed throughout that request's model/tool iterations.

The router is called at most once. It cannot execute domain tools or return the final user-facing
answer. Invalid plans, tool permissions, argument validation, tool execution and limits still belong
to their existing components. Context-window rejection remains a provider/runtime error; no new
silent truncation was introduced for Arch-Router. Keep long inputs within the loaded server context.

## Studio and recording

Settings retain the existing enable toggle and loaded/custom model selection. **Router output
format → Named routes** selects this protocol; Boolean remains for compatible alternative models.
Executor availability and optional planner settings remain separate. CPU/MPS/confidence controls
from the removed local classifier are gone.

Run details → Reasoning Router displays selected route, normalized thinking decision, applied
executor mode, status/fallback, duration and available token usage. It does not display fabricated
classification probabilities. Existing executor invocation cards and tool correlations remain intact.

Full recording may retain the exact routing prompt after existing redaction. Metadata mode excludes
its text. Temporary mode writes nothing. Ordinary WebSocket projections omit private prepared input
and raw routing output. Existing session/replay/export mechanisms are unchanged. Old classifier
records remain readable as historical metadata, but cannot invoke a removed classifier. New traces
do not serialize obsolete classifier fields. No database tables or migration were added.

## Verification and model provenance

- [Official model](https://huggingface.co/katanemo/Arch-Router-1.5B)
- [Official GGUF files](https://huggingface.co/katanemo/Arch-Router-1.5B.gguf)
- [Model license](https://huggingface.co/katanemo/Arch-Router-1.5B.gguf/blob/main/LICENSE)
- [LM Studio structured-output API](https://lmstudio.ai/docs/developer/openai-compat/structured-output)

The checkpoint is a routing-trained generative Qwen2.5-1.5B derivative, not a classifier head.
Its original routing task is not a measured Qwen thinking-benefit oracle. Named ON/OFF descriptions
adapt that interface and need evaluation. The current repository includes a custom Katanemo
Community License; it is not Apache-2.0. This work uses externally loaded weights for local testing,
not bundled model redistribution or commercial deployment. Review its terms for future distribution.

Small reproducible checks (write new directories; no retries):

```bash
# YourMeow: model-only routing, no executor or tools
.venv/bin/python -m examples.evaluate_arch_router --output /private/tmp/arch-routing-new

# NegoCat: four adaptive turns and two direct OFF controls, temporary recording DB
.venv/bin/python examples/verify_arch_router.py --output /private/tmp/arch-smoke-new
# One separately identified warm greeting after that campaign
.venv/bin/python examples/verify_arch_router.py --warm-greeting --output /private/tmp/arch-warm-new
```

The actual measured run is documented in the [verification report](arch-router-verification.md).
A selected route is a model decision, not proof that its chosen reasoning mode is optimal.

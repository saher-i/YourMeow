> Historical M4.8.2 evidence. The Transformers classifier implementation, dependency extras,
> evaluation scripts and active Studio controls were removed at the user's request. Results below
> are preserved unchanged. Current routing uses LM Studio; see [Arch-Router](arch-router.md).

# Classification-based reasoning routing (M4.8.2)

The optional classifier makes one binary decision before the existing agent loop. It performs a
forward pass, not JSON generation. It cannot invoke tools. NegoCat currently defaults to this CPU
router, Qwen execution in Adaptive mode and PlanCat OFF. This is a provisional development choice:
read the [measured results and limitations](classifier-router-verification.md).

```mermaid
flowchart TD
    U[User request and conversation] --> O{Explicit executor ON/OFF?}
    O -->|Yes| Q[Existing LangGraph model-tools loop]
    O -->|Adaptive| D[Router interface / RouterDispatcher]
    D --> C[ClassifierRouter: local sequence classifier]
    D --> G[ReasoningRouter: existing generative backend]
    C --> R[Normalized RoutingTrace]
    G --> R
    R --> P[Optional independent PlanCat]
    P --> Q
    R --> Q
    Q --> S[Existing events, profiler metrics and SessionRecorder]
```

## Installation and explicit model acquisition

From YourMeow, use its repository-local Python environment:

```bash
.venv/bin/python -m pip install '.[llm,runtime,studio,sessions,inference,classifier,dev]'
```

This host uses regular local wheels because editable `.pth` discovery was unreliable. After changes,
build YourMeow and NegoCat locally and install both wheels into NegoCat's `.venv` (and `.venv-wheel`
when verifying it). There is no publishing step. `classifier` adds Torch, Transformers and safetensors;
base imports, model inspection, storage, mock execution and the generative router do not require them.

Model acquisition is **separate** from serving. The runtime always requests `local_files_only=True`,
`trust_remote_code=False`, `use_safetensors=True`; it never runs repository Python or loads training
pickle files. This authorized checkpoint is cached at revision
`cf3084ab34a0984b03ea73d3dc46c8ecaf768b2b`.

For a new machine, explicitly download only reviewed inference files:

```python
from huggingface_hub import snapshot_download

snapshot_download(
    "AmirMohseni/reasoning-router-0.6b",
    revision="cf3084ab34a0984b03ea73d3dc46c8ecaf768b2b",
    allow_patterns=[
        "config.json",
        "tokenizer.json",
        "tokenizer_config.json",
        "vocab.json",
        "merges.txt",
        "added_tokens.json",
        "special_tokens_map.json",
        "chat_template.jinja",
        "model.safetensors",
        "README.md",
    ],
)
```

## Public API and lifetime

```python
from yourmeow import ModelConfig
from yourmeow.planning import (
    ClassifierOptions,
    ClassifierRouter,
    PlanningConfig,
    RouterConfig,
)
from yourmeow.runtime.graph import LangGraphRuntime

shared_router = ClassifierRouter()  # lazy; no torch import or model load yet
router_config = RouterConfig(
    enabled=True,
    implementation="classifier",
    timeout_seconds=60,
    model=ModelConfig(provider="transformers", name="AmirMohseni/reasoning-router-0.6b"),
    classifier=ClassifierOptions(
        device="cpu",
        confidence_threshold=None,
        context_mode="conversation",
        max_input_tokens=512,
        revision="cf3084ab34a0984b03ea73d3dc46c8ecaf768b2b",
    ),
)
planning = PlanningConfig(
    enabled=False,
    reasoning_mode="adaptive",
    router=router_config,
    model=ModelConfig(provider="mock", name="unused-planner"),
)
runtime = LangGraphRuntime(router=shared_router, planning=planning)
# Inject runtime into any YourMeow agent; no domain dependency is involved.
# At application shutdown, after cancelling/joining its executions:
# await shared_router.aclose()
```

`Router` is the common async protocol. `ReasoningRouter` remains the generative implementation.
`RouterDispatcher(generative=..., classifier=shared_router)` selects per-request configuration.
Ownership flags distinguish per-agent generative clients from the borrowed application classifier.
NegoCat Studio registers the shared pool in `Studio(resources=(shared_router,))`; fresh agents borrow
it rather than reloading weights each run. The model/revision/device key caches one runner. Changing
threshold or context mode does not reload it; changing model/revision/device replaces the idle runner.
One dedicated worker serializes inference and model replacement, keeping the event loop responsive
and preventing concurrent model mutation. This is a bounded model resource, not a second agent loop.

## Decision policy, deadlines and cancellation

- Native argmax follows the checkpoint's actual `id2label`/`label2id`; this checkpoint maps
  `0=no_think`, `1=think`. Labels, shape and finite normalized scores are validated.
- Native `no_think` requests executor OFF; `think` requests ON. Scores are **uncalibrated softmax
  scores**, not correctness probabilities. Trace probability field names denote class scores only.
- An optional confidence threshold requests ON when the native winning score is below it. The native
  label and score remain visible. No threshold is the default; no silent tuning or retries occur.
- Missing dependencies, uncached models, invalid labels, unsupported MPS, context errors and timeouts
  produce fallback traces; Adaptive requests ON. Raw exceptions are not transported or retained.
- Explicit ON/OFF skips routing entirely. Optional PlanCat still runs if explicitly enabled; planner
  failure selects ON in Adaptive. Without the router, existing PlanCat adaptive recommendations work.
- With both components disabled, configured executor inference remains in force. The runtime does
  not mutate shared model configuration; the decision remains fixed across the request's tool loop.
- Queueing, initialization and prediction share the router deadline and overall runtime deadline.
  Cancellation propagates and never starts executor inference as fallback. A running synchronous
  forward/load cannot be forcibly killed; cancellation stops awaiting it, and a cancellation flag
  prevents a load from starting prediction afterward. Shutdown waits for outstanding native work.

## Model-compatible context

The documented input is plain prompt text. `latest` sends the latest user message verbatim without
chat templates or agent system/tool-schema injection. `conversation` is an explicitly experimental
extension: ordered prior user/assistant/tool text and tool-call proposals, followed by the current user
request. No summarizer or additional LLM is used. It excludes system/developer messages and complete
tool definitions. Previously returned results are immutable text context, never re-executed actions.

The classifier was not trained for multi-turn routing. Contextual corrections and references are
therefore not guaranteed to be classified correctly. The two formats agreed on the small fixture
set, but their scores differed; the actual longer correction selected OFF.

The effective limit is the minimum of the configured cap, architectural position limit and tokenizer
limit. Oldest complete messages are dropped with `context_truncated`, original/retained token counts
and a retained-input fingerprint. The latest request is never silently shortened; an oversized latest
request fails conservatively. Dropping old messages can lose relevant facts. Executor history is not
truncated or changed by this preprocessing. NegoCat starts with a 512-token classifier cap; configure
it in Python when studying other caps rather than assuming the model's 40,960-position limit is cheap.

## Studio and privacy

Settings → Lightweight Reasoning Router exposes implementation, model, CPU/MPS/Auto, context mode
and optional threshold. Generative mode retains registered/dynamically discovered models and custom
IDs. Classifier mode accepts a cached model ID and never requests cloud inference. PlanCat controls
and Qwen executor availability remain independent. Changes apply to subsequent runs.

Run details → Reasoning Router displays native label, ON/OFF scores, threshold effect, actual device,
initialization, prediction/forward latency, reuse, truncation and applied executor mode. Existing
inference metrics distinguish client measurements from unknown server metrics. There are no generated
router output/reasoning tokens in classification; unavailable generation metrics remain unavailable.

Private prepared input is excluded from ordinary WebSocket transport. Full recording can retain its
redacted text/fingerprint; metadata mode retains permitted scores/timing/status without input text;
OFF writes nothing. Existing redaction, session isolation and Preference Lab protections remain in
force. Old traces lacking classifier fields render as generative/unknown without migration. No SQL
schema change or new trace tables were needed.

## Manual NegoCat launch

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
# Open http://127.0.0.1:8000

# Optional alternatives:
python examples/studio.py --router-implementation generative --router-model liquid/lfm2.5-1.2b
python examples/studio.py --thinking off       # skip routing
python examples/studio.py --thinking on        # skip routing
python examples/studio.py --planner            # optional independent advisory PlanCat
python examples/studio.py --no-router          # configured executor inference
python examples/chat.py --runtime --router-implementation classifier
```

New chats remain temporary unless recording is explicitly selected. The first adaptive classification
loads weights; later requests reuse them. Keep LM Studio running with Qwen available. Do not start a
second Studio on the same port or with the same SQLite writer lease. MPS is selectable but CPU is the
measured default; Auto prefers available MPS, not a benchmark-based optimal device.

Try a greeting, `$90 → $65` savings, missing target information, multiple offers with hard constraints,
and a correction on the next turn. Inspect actual decisions and outputs; no semantic correctness
badge or task-success guarantee is implied by a completed run.

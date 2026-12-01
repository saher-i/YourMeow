# YourMeow

The Meow for your own Cat.

A model-agnostic Python framework for specialized agents such as [NegoCat](https://github.com/saher-i/NegoCat): model connectors, validated tool
execution, local Studio, sessions, invocation inspection, preference collection and optional
reasoning/planning components. **Voice is the next proposed capability; it is not implemented yet.**

Python 3.11+; the base install depends only on Pydantic. Inference, LangGraph, Studio, SQLite,
profiling and Qdrant integrations are optional. NegoCat is the first independent consumer.

## Current state

| Capability | Implemented behavior |
|---|---|
| Agent foundation | Typed configuration, injected backends, explicit mock execution, caller-supplied history |
| Model connector | LiteLLM, streaming and non-streaming calls, local/cloud provider abstraction, normalized tool calls and usage |
| Agent runtime | Existing LangGraph model/tool loop, strict argument validation, sequential tools, deadlines, cancellation and execution limits |
| Tool calling | Native strategy or optional structured JSON action adapter; exact argument schemas are enforced locally without coercion |
| Studio | Monochrome chat UI, configurable model availability, request settings, live events and historical invocation inspection |
| Sessions | Opt-in memory/SQLite persistence, full/metadata/off policies, context restoration, exports and read-only replay |
| Preference Lab | Identical-context model-only candidates, blind human labels, provenance and revision controls, native and eligible DPO-oriented exports |
| Inference profiling | Client timing, available provider metrics, token usage, optional memory sampling and reproducible benchmark artifacts |
| Adaptive reasoning | Optional once-per-request router; explicit ON/OFF overrides; request-scoped decisions and conservative failure fallback |
| PlanCat | Optional independent upfront advisory planner; no domain tools and no replacement execution loop |
| CacheCat | Reviewed exact replies, optional local embeddings/Qdrant shadow lookup, optional explicitly drained JudgeCat verifier |
| Acknowledgments | Separate delayed authored utterances with optional semantic catalog selection and recorded provenance |
| Tool-supplied final replies | Trusted application callback can end a successful tool batch without another model invocation |

**Runtime completion is not proof of task success.** Models can select unsupported arguments,
misread tool results, make arithmetic claims incorrectly or omit a workflow step. Tests and recorded
live failures are documented separately; prompting and JSON validation do not establish semantic grounding.

## Architecture

```mermaid
flowchart TD
    C[Consumer agent: prompts, tools, policies] --> A[YourMeow agent facade]
    S[Studio / Python application] --> A
    A --> R[Optional LangGraph runtime]
    R --> P[Optional cache / reasoning router / planner]
    P --> M[Existing model and tool loop]
    M --> B[ExecutionBackend / LiteLLM]
    M --> T[Tool registry / validation / execution]
    R --> E[Runtime events / optional SessionRecorder]
    E --> D[Studio inspection / SQLite / exports]
    D --> L[Preference Lab: model-only candidates and labels]
```

The backend performs model invocations; the runtime orchestrates tools. Studio presents and transports
execution events rather than running a second agent loop. Credentials and executable functions do not
belong in serialized execution state. Consumers depend on YourMeow; YourMeow never depends on NegoCat.

## Install and quick start

Base/mock development:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python examples/minimal_agent.py
```

Full local development stack, including optional embedded Qdrant support:

```bash
python -m pip install -e '.[llm,runtime,studio,sessions,inference,cache,dev]'
cd apps/studio
npm ci
npm run build
cd ../..
```

No command here downloads models or starts inference servers. Register a consumer with
`yourmeow.studio.Studio`; see [Studio setup](docs/studio.md). For a working consumer host,
use the [NegoCat README](../NegoCat/README.md).

```python
from yourmeow import AgentConfig, MockBackend, ModelConfig, YourMeow

agent = YourMeow(
    config=AgentConfig(name="MyCat", model=ModelConfig(provider="mock", name="echo")),
    backend=MockBackend(),
)
# In an async function:
# response = await agent.run("Hello")
```

Inject `LiteLLMBackend` for actual inference and `LangGraphRuntime` for executable tools.
Without a runtime, `run` returns `AgentResponse` and streaming yields backend `StreamEvent`s;
with a runtime, they return `RunResult` and `RuntimeEvent`s. See [runtime API](docs/runtime.md).

### Providers and configuration

The connector supports local LM Studio, MLX Serve and Ollama routes, plus supported LiteLLM cloud
providers. Configure provider/model/endpoint explicitly; availability and supported inference options
depend on the actual server and model. There is no implicit executor-model substitution.

`ModelConfig(tool_calling="structured")` is optional; native remains the default. The current
structured strategy uses a simple JSON envelope and exact local per-tool validation. It does **not**
claim every argument constraint is enforced by the server's decoding grammar. Thinking/structured
compatibility is engine-version dependent; historical LM Studio/MLX failures remain in the reports.

Reasoning router, planner, model allowlists and failure policies are configurable consumer choices.
Arch-Router and Qwen are NegoCat's configuration, not framework-wide requirements. The earlier
standalone Transformers classifier and Liquid router implementation are retired.

## Reliability, privacy and recording

- Only registered executable tools run; validation does not coerce invalid arguments. Native
  `invalid_arguments` blocks that tool for the rest of the request. The next request resets the block.
- Tools have no automatic side-effect retries. Optional bounded model timeout/empty-response retries
  are explicit runtime settings and appear in traces; cancellation is not a retry trigger.
- A tool's optional trusted `final_response` callback can supply a final reply when the batch succeeds
  and exactly one callback supplies text. Failed or ambiguous batches retain normal handling.
- Streamed model text can be provisional. Consumers must not treat tool-associated drafts, hidden
  reasoning or incomplete structured output as final answers or executable actions.
- Recording is opt-in. Full retains redacted content; metadata-only omits content; off does not persist
  the run. Redaction is best effort, not a guarantee that arbitrary user data contains no secrets.
- Replay is inspection, not re-execution. Session restoration does not automatically repeat side effects.
- SQLite uses a single-writer-process policy. Cancellation cannot forcibly stop synchronous worker
  threads or guarantee remote inference stops immediately.

See [sessions](docs/sessions.md), [schema](docs/sessions-schema.sql),
[invocation observability](docs/reliability-observability.md) and [engineering lessons](docs/engineering-lessons.md).

## CacheCat and JudgeCat: what is active

CacheCat serves approved exact replies. Embeddings and Qdrant can retrieve semantic candidates in
**shadow mode** without replacing the response. A similar message can still contain a new price,
constraint or question; similarity is not authorization to discard it.

YourMeow includes an optional JudgeCat verifier adapter and explicit off-path queue draining for
reviewing future exact aliases. NegoCat does not enable automatic verification, semantic promotion
or session mining. This is not a complete production JudgeCat evaluator or a fully implemented dynamic-caching system. Contextual acknowledgment selection is separate from answer-cache serving.

Research reference: Singh et al., [*Asynchronous Verified Semantic Caching for Tiered LLM
Architectures* (2026)](https://arxiv.org/abs/2602.13165). CacheCat's design is informed by this work;
the active NegoCat integration serves reviewed exact replies, with semantic matches shadow-only
and automatic promotion disabled. This is not a full reproduction of the paper.

See [CacheCat design](docs/cachecat.md), [implementation report](docs/cachecat-implementation-report.md),
[contextual acknowledgments](docs/contextual-acknowledgements-report.md) and
[reviewed-hold verification](docs/reviewed-hold-fast-path.md).

## Roadmap: proposed, not implemented

| Goal | Next work and boundary |
|---|---|
| Voice / M5 | Generic voice adapter around the existing runtime, browser simulations, speech delivery tracking, interruptions and private approval integration |
| Telephone negotiation | After voice validation: SIP/carrier connection, IVR/DTMF, holds, transfers and supervised calls; real acceptance needs separate authorization |
| Semantic cache promotion | Evaluate off-path JudgeCat verification, context validity, audit records and false matches before enabling new reply reuse |
| MeowEval | Reusable task/trajectory evaluation beyond today's development scripts; distinguish infrastructure correctness from agent quality |
| JudgeCat evaluation | Auditable automated quality checks, calibrated against human judgments; existing cache verifier is only a narrow foundation |
| SFT / DPO | Curate supported training examples, run training separately and compare held-out quality/latency against the base model |
| Tool-aware preference training | Extend compatibility deliberately; current text-only DPO export excludes tool contexts rather than flattening them |
| M6 dashboard / scaling | Aggregate metrics, recording backpressure, storage/concurrency design and operational controls after measured need |

**Preference Lab collects and exports data; it does not train a model.** Strict preference exports
exclude ties, skipped/neither-acceptable labels, failures, identical outputs and other ineligible data.
Different trajectories are not automatically valid identical-context preference pairs. Future training
must preserve provenance, separate training/evaluation sets and retain baseline failures.

The [voice and telephony proposal](docs/negocat-voice-and-telephony-proposal.md) recommends LiveKit,
ElevenLabs streaming TTS and a replaceable STT provider, starting in the browser. Paid services, model
acquisition, deployment and real calls require separate decisions; no voice feature is enabled by this roadmap.

## Verification

Most tests are deterministic and offline; live scripts require explicit local model configuration.
Latest recorded approval-handoff verification: **412 Python tests passed, 1 skipped; 70 frontend tests
passed; frontend build passed**. These are a dated development snapshot, not live test results for
this README update. NegoCat has its own tests and live negotiation reports.

```bash
python -m pytest -q
python -m ruff check .
python -m build
cd apps/studio
npm test
npm run build
npm run test:e2e
```

Browser test configuration and server prerequisites are documented in [Studio](docs/studio.md).
Live experiments preserve unsuccessful outputs; small development datasets do not prove general reliability.

## Documentation and historical evidence

- [Architecture](docs/architecture.md) and [runtime](docs/runtime.md)
- [Studio](docs/studio.md), [model switching](docs/model-switching.md), [sessions](docs/sessions.md)
- [Preference Lab and DPO export eligibility](docs/preferences.md)
- [Inference profiling](docs/inference-optimization.md) and [benchmark report](docs/inference-benchmark-report.md)
- [Current Arch-Router integration](docs/arch-router.md) and [optional PlanCat](docs/plancat.md)
- [Structured tool calling](docs/constrained-tool-calling.md) and [streaming semantics](docs/streaming-verification.md)
- [Engineering lessons and interview questions](docs/engineering-lessons.md)
- Milestone reports: [M3](docs/m3-verification.md), [M4](docs/m4-verification.md),
  [M4.5](docs/m45-verification.md), [Negotiator Mode](docs/m483-verification.md)
- Historical experiments: [phased adaptive reasoning](docs/adaptive-reasoning-benchmark-report.md),
  [controlled invocation replay](docs/offline-reasoning-evaluation-report.md),
  [retired Liquid router](docs/liquid-router-retirement.md)

Historical reports describe the code and model observations at that time, not necessarily current
defaults. Preserve their raw evidence when updating implementation or documentation.

## References and acknowledgments

### Software and models used

| Project | Role in this repository |
|---|---|
| [LiteLLM](https://docs.litellm.ai/) | Unified model connector used by `LiteLLMBackend` |
| [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) | Existing model/tool execution graph |
| [LM Studio](https://lmstudio.ai/docs/developer) | Local inference API used in development and routing experiments |
| [MLX Serve](https://github.com/ddalcu/mlx-serve) | Native local inference server used for the current MLX executor and embeddings |
| [MLX](https://github.com/ml-explore/mlx) | Underlying Apple Silicon array/inference ecosystem; distinct from the MLX Serve application |
| [Pydantic](https://docs.pydantic.dev/latest/) and [JSON Schema](https://json-schema.org/draft/2020-12) | Typed contracts and structural validation |
| [FastAPI](https://fastapi.tiangolo.com/) and [React](https://react.dev/) | Studio backend transport and frontend |
| [SQLite](https://www.sqlite.org/docs.html) | Local session and preference persistence |
| [Qdrant](https://qdrant.tech/documentation/) | Optional semantic candidate index; not the authoritative approval store |
| [Arch-Router-1.5B](https://huggingface.co/katanemo/Arch-Router-1.5B) / [GGUF distribution](https://huggingface.co/katanemo/Arch-Router-1.5B.gguf) | NegoCat's configured reasoning router, not a framework-wide model requirement |
| [Qwen 3.5 9B MLX 4-bit distribution](https://huggingface.co/lmstudio-community/Qwen3.5-9B-MLX-4bit) | Current NegoCat development executor; model/quantization attribution |
| [BGE small English v1.5 MLX 4-bit distribution](https://huggingface.co/mlx-community/bge-small-en-v1.5-4bit) | Optional local similarity embeddings used in CacheCat and acknowledgment experiments |

### Research and future direction

- Singh et al., [*Asynchronous Verified Semantic Caching for Tiered LLM Architectures*
  (2026)](https://arxiv.org/abs/2602.13165): informs CacheCat's design; current serving and promotion
  limitations are described above.
- [*Arch-Router: Aligning LLM Routing with Human Preferences*](https://arxiv.org/abs/2506.16655):
  research behind the pretrained router; our application uses configured routes for thinking selection.
- Rafailov et al., [*Direct Preference Optimization: Your Language Model is Secretly a Reward Model*
  (2023)](https://arxiv.org/abs/2305.18290): reference for future preference training, not a claim that
  YourMeow implements or runs DPO training.

Proposed voice integrations: [LiveKit](https://docs.livekit.io/agents/),
[ElevenLabs streaming TTS](https://elevenlabs.io/docs/eleven-api/guides/how-to/text-to-speech/streaming),
[Deepgram Flux](https://developers.deepgram.com/docs/flux/quickstart) and
[Twilio SIP trunking](https://www.twilio.com/docs/sip-trunking). These are research/design references,
not installed or completed voice integrations. See the [proposal](docs/negocat-voice-and-telephony-proposal.md).

These references acknowledge upstream work, not endorsement. Availability and behavior depend on
the installed versions; model weights, distributions and software retain their respective licenses.

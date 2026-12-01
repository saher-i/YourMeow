# YourMeow

The Meow for your own Cat.

A model-agnostic Python framework for specialized agents such as [NegoCat](https://github.com/saher-i/NegoCat).
It provides model access, tool execution, Studio, recording, preference collection and optional reasoning/planning.
**Voice and model training are future work.** Python 3.11+; integrations are optional dependencies.

## Architecture

```mermaid
flowchart TD
    UI[Studio or Python application] --> A[Consumer agent: prompts, tools and policies]
    A --> R[YourMeow runtime]
    R --> C{Optional reviewed reply cache}
    C -->|Hit| F[Final response]
    C -->|Miss or disabled| P[Optional request-scoped reasoning router and planner]
    P --> M[LangGraph model node / ExecutionBackend]
    M <--> L[LiteLLM / configured inference provider]
    M -->|Tool calls| T[Registry / strict validation / sequential execution]
    T -->|Continue| M
    T -->|Trusted tool-supplied final reply| F
    M -->|Conversational response| F
    R -. Runtime events .-> S[SessionRecorder / optional SQLite]
    S --> I[Studio inspection / exports / read-only replay]
    S --> E[Preference Lab: model-only candidates / human labels / exports]
```

Consumers own domain logic; YourMeow owns orchestration and reusable infrastructure. Studio does not
run a second agent loop. Without a runtime, the agent facade supports direct backend completions.

## Available today

- **Inference and tools:** LiteLLM connector, streaming, native or structured JSON tool actions,
  exact local schema validation, execution limits, cancellation and explicit bounded model retry settings.
- **Studio and sessions:** model settings, tool cards, invocation inputs/outputs and metrics,
  opt-in full/metadata/off recording, restoration, exports and read-only replay.
- **Reasoning:** optional once-per-request router, explicit ON/OFF overrides and independent advisory PlanCat.
- **CacheCat:** approved exact replies; optional embeddings/Qdrant semantic lookup remains shadow-only.
  Contextual authored acknowledgments are separate from answer-cache serving.
- **Preference Lab:** blind human comparisons from identical inputs, revision/provenance controls and
  eligible native/DPO-oriented exports. Candidate generation never executes tools.
- **Profiling:** client timing, available provider/token metrics and optional memory sampling.

Schema validity does not prove semantic grounding or task success. Provisional streamed text is not
necessarily a final answer. Tools are not automatically retried; cancellation cannot forcibly stop
synchronous work or guarantee remote inference stops. Recording redaction is best effort.

## Quick start

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python examples/minimal_agent.py
```

For the complete local development stack:

```bash
python -m pip install -e '.[llm,runtime,studio,sessions,inference,cache,dev]'
cd apps/studio
npm ci
npm run build
```

Register a consumer with `yourmeow.studio.Studio`; use [NegoCat's launcher](https://github.com/saher-i/NegoCat)
for the working negotiation UI. Models and inference servers are configured separately; these commands
do not download models or start servers. Keep the trusted local Studio interface private.

## Next goals

| Goal | Planned scope |
|---|---|
| Voice and telephone calls | LiveKit adapter, ElevenLabs TTS and replaceable STT; browser tests before supervised SIP calls |
| Verified cache expansion | Evaluate off-path JudgeCat verification and audited promotion before enabling new reply reuse |
| MeowEval / JudgeCat | Broader task evaluation and human-calibrated automated checks |
| SFT / DPO | Curated datasets, separate training and held-out quality/latency evaluation |
| Scaling | Aggregate observability, recording backpressure and storage/concurrency improvements |

The optional cache verifier is a narrow foundation, not a full JudgeCat evaluator. Automatic cache
promotion is disabled in NegoCat. Preference exports do not train models; current text-only DPO exports
exclude tool contexts. Voice, telephony, fine-tuning and trained adaptive routers are not implemented.
See the [voice proposal](docs/negocat-voice-and-telephony-proposal.md) for the proposed rollout.

## Development

```bash
python -m pytest -q
python -m ruff check .
python -m build
cd apps/studio
npm test
npm run build
npm run test:e2e
```

Latest recorded development verification: **412 Python tests passed, 1 skipped; 70 frontend tests passed**.
These are prior results, not tests rerun for this README edit. Most tests are offline; live checks are explicit.

## References

- Framework: [LiteLLM](https://docs.litellm.ai/), [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview),
  [Pydantic](https://docs.pydantic.dev/latest/), [JSON Schema](https://json-schema.org/draft/2020-12),
  [FastAPI](https://fastapi.tiangolo.com/), [React](https://react.dev/), [SQLite](https://www.sqlite.org/docs.html),
  [Qdrant](https://qdrant.tech/documentation/).
- Local inference: [MLX Serve](https://github.com/ddalcu/mlx-serve), [MLX](https://github.com/ml-explore/mlx),
  [LM Studio](https://lmstudio.ai/docs/developer).
- NegoCat models: [Qwen MLX 4-bit](https://huggingface.co/lmstudio-community/Qwen3.5-9B-MLX-4bit),
  [Arch-Router GGUF](https://huggingface.co/katanemo/Arch-Router-1.5B.gguf),
  [BGE MLX 4-bit](https://huggingface.co/mlx-community/bge-small-en-v1.5-4bit); these are consumer choices.
- Research: [verified semantic caching](https://arxiv.org/abs/2602.13165),
  [Arch-Router](https://arxiv.org/abs/2506.16655), [DPO](https://arxiv.org/abs/2305.18290).
  CacheCat is informed by the caching paper, not a full reproduction; DPO training is future work.
- Proposed voice stack: [LiveKit](https://docs.livekit.io/agents/), [ElevenLabs](https://elevenlabs.io/docs),
  [Deepgram Flux](https://developers.deepgram.com/docs/flux/quickstart), [Twilio SIP](https://www.twilio.com/docs/sip-trunking).

Upstream software/models retain their licenses. References do not imply endorsement.

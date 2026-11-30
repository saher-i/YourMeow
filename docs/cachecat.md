# CacheCat: reviewed replies and delayed acknowledgments

CacheCat is an optional response-reuse service, separate from inference-engine prompt/KV caching.
It is application-owned and injected into the existing runtime. No second agent loop was added.
NegoCat supplies neutral starter replies and eligibility rules; YourMeow contains no negotiation rules.

```mermaid
flowchart TD
  A[Register incoming message and begin recorded request] --> B[Consumer cache eligibility]
  B --> C[SQLite exact reviewed lookup]
  C -->|Eligible hit| D[Final cached reply; zero model calls]
  C -->|Miss| E[Optional local embedding and Qdrant lookup]
  E --> F[Shadow candidate only]
  F --> G[Existing router, optional PlanCat and executor loop]
  B -->|Ineligible| G
  F -. explicit write consent .-> H[Bounded in-memory verification queue]
  H -. explicit off-path idle drain .-> I[Optional JudgeCat model-only verification]
  I -->|Approve unchanged eligible entry| J[Exact verified alias for future requests]
```

## Defaults and boundaries

- Framework caching and acknowledgments are disabled unless injected.
- NegoCat Studio enables five bundled exact replies: two Advisor greetings and three Negotiator holds.
  Advisor greetings require empty prior conversational history. Negotiator replies require an active call.
- These are authored developer seeds, **not human preference labels or validated model outputs**.
  Inspect/edit `NegoCat/negocat/data/cache_seed.json`; draft entries never serve.
- Matching only strips surrounding whitespace and normalizes Unicode NFC. It does not classify intent.
- Every scope includes consumer policy version, mode, and base prompt fingerprint. Changing the prompt
  invalidates old scope matches. NegoCat only permits neutral replies that do not depend on brief values.
  A different consumer must include all answer-relevant state/permission versions in its scope.
- No offer assessment, calculations, tool results, authorization, approval or acceptance is cached.
  New monetary offers and corrections run through the unchanged executor/tool loop.
- Semantic candidates are **shadow-only**. Similarity scores are not correctness probabilities.
  The default 0.9 threshold selects inspection candidates, not production answer acceptance.
- No automatic session mining or query persistence. Recording consent does not grant cache-write consent.
  NegoCat sets `allow_verification=False`; JudgeCat is not active in the Studio defaults.
- The optional JudgeCat adapter and explicit `review_pending()` idle drain are implemented.
  Automatic background scheduling, cache administration UI, and session-mining/review workflows are deferred.
  A judge approval is experimental model evidence, not proof of equivalence or human approval.

## Public API

```python
from yourmeow.cache import CacheCat, CacheEntry, CacheRequest, CacheStore
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime.models import AcknowledgementConfig

cache = CacheCat(CacheStore("/your/local/cache.sqlite3"))
await cache.seed([CacheEntry(
    scope="notebook:neutral:prompt-v1",
    request="Hello.", response="Hello!",
    review_status="approved", reviewed_by="your-review-process-v1",
    provenance="Authored neutral starter reply", max_history_messages=0,
)])
runtime = LangGraphRuntime(
    cache=cache,
    cache_request=lambda messages: CacheRequest(
        text=messages[-1].content, scope="notebook:neutral:prompt-v1",
        history_messages=len([m for m in messages[:-1] if m.role not in ("system", "developer")]),
    ),
    acknowledgement=AcknowledgementConfig(text="Let me think for a moment.", delay_seconds=1),
)
```

Share `cache` across fresh run agents. The application owns its store, HTTP client, Qdrant client,
and optional JudgeCat backend. Closing a run must not close those shared resources.

### Local embeddings and Qdrant

Install the optional `yourmeow[cache]` dependency (Qdrant client). No model is downloaded by YourMeow.
Use `LocalEmbedder` with an explicitly selected local OpenAI-compatible `/v1/embeddings` endpoint.
`verify_model()` checks the exact registered ID and advertised embedding capability before startup.
This matters because the installed MLX Serve can silently select a default model for an unknown name.
The adapter checks finite vector values; Qdrant checks vector dimensions and cosine distance.
Model-specific input prefixes are explicit configuration, applied identically to indexed and query text.

`QdrantIndex` accepts an injected `AsyncQdrantClient`. Either:

- `AsyncQdrantClient(path="/local/vectors")`: embedded, single-process directory ownership.
- `AsyncQdrantClient(url="http://127.0.0.1:6333")`: local server, suitable for multiple processes.

Use a new collection per embedding checkpoint, quantization, preprocessing/prefix, and dimension.
Call `initialize()` then explicit `reindex()` during startup/maintenance. Never rebuild the seed
index in the request path. Queries only index approved seed requests, not raw conversation history.
SQLite always rechecks scope, review status, history limits, expiry and deletion after vector search.
A stale Qdrant point cannot resurrect deleted content. Periodic rebuilding can remove stale points.

### Optional JudgeCat

Inject `JudgeCat(backend, model)` as `CacheCat(..., verifier=judge)` using the existing model-only
structured-output boundary. It receives no executable tools. It rejects malformed, incomplete,
truncated or tool-requesting completions. No retries are added.

Only requests with separate `allow_verification=True` consent may enter its bounded queue. Supply
`source_session_id` when data comes from a session. During an explicitly scheduled idle interval,
call `await cache.review_pending(timeout_seconds=30)` off the foreground request path. This returns
review outcomes for the caller to audit and promotes approved exact paraphrases for future requests.
The current request still uses the executor. No automatic LLM judge is enabled by default, avoiding
unmeasured GPU competition with Qwen. Review reasons may contain private text: apply your redaction
policy before persisting them. Cache data is local plaintext; do not treat it as a secure vault.

Updates to an entry revoke its aliases. Deletion tombstones prevent in-flight verification from
re-creating aliases derived from a deleted source. `SessionService(deletion_hooks=(cache.delete_source,))`
invokes cleanup for Studio deletion and retention cleanup before deleting the source session.
Direct database changes bypass application hooks and must not be used for application deletion.

## Acknowledgments and Studio

The initial NegoCat implementation supplied “Hmm, let me think for a moment.” after approximately
one second without visible substantive output. Current NegoCat selects contextual authored wording
or rotates neutral variants, as described in the contextual acknowledgment update below. It is a literal consumer-owned phrase, with no model call.
It happens at most once per streamed user request, including tool rounds and retries.
A final/error/cancellation or already-visible draft suppresses a pending acknowledgment.
A delivered acknowledgment remains visible after cancellation, independently of the final answer.
Non-streaming `run()` does not pretend an acknowledgment was delivered.

The runtime emits `acknowledgement`, with elapsed time, separately from `model_event` and
`final_response`. A bounded event relay keeps the execution generator in one task so monotonic
request deadlines and cancellation remain intact. The relay is closed on cancellation/disconnect.

Studio displays the acknowledgment, cache provenance and measured lookup/embedding/index durations.
Cached answers are labeled **CacheCat · reviewed reply**. They create no fake model invocation,
provider model, token usage, or inference latency. Cache misses retain actual inference metrics.
Existing stage indicators remain based on model/router/tool events, not filler text.

Full recording retains acknowledgment text and cache events through existing redaction.
Metadata retains the acknowledgment event/timing but not its text or final content. Off mode
writes neither to the session repository. Historical events restore through the existing replay
path; no model or tool is invoked. Preference Lab remains invocation-based: a cache hit has no
recorded model invocation to turn into a preference candidate.

## Relation to Apple's paper

[Apple's Krites paper](https://machinelearning.apple.com/research/semantic-caching) motivates
keeping verification off the critical path and promoting vetted reuse for future requests.
This implementation is a conservative first stage: exact curated answers, shadow retrieval,
and optional explicit verification. It does not reproduce the paper's entire tiered policy.
The paper's “up to 3.9×” concerns curated-answer coverage in trace simulations, not a promised
NegoCat latency speedup. Cache misses still pay normal Qwen execution cost plus bounded lookup.
Acknowledgments reduce silence, not actual reasoning latency.

## Contextual acknowledgment update

NegoCat now optionally uses the already configured local embedder to select authored filler from
`negocat/data/acknowledgements.json`. This is semantic nearest-exemplar selection, not generative
LLM inference or the executor's reasoning router. It only selects a short utterance or suppresses it.
Offers, corrections, objections and greetings have different wording. Hold requests and courtesies
can suppress filler. No financial terms, constraints, acceptance decisions or tool calls are generated.

`yourmeow.acknowledgements.SemanticAcknowledgements` is generic and receives consumer-owned data
and an injected embedder. Initialize its immutable exemplar vectors once during application startup.
The runtime's optional `acknowledgement_selector(messages)` callback returns an
`AcknowledgementChoice`. NegoCat unwraps its latest representative statement without sending the
private brief or full tool schemas to BGE. Conversation turn position selects a wording variant;
this is not full multi-turn intent understanding. Without an embedder, neutral phrases rotate.

The callback runs after a cache miss and before routing/executor inference, within the original
request deadline. A 150ms selection bound falls back to neutral wording without retries; cancellation
stops the request. This avoids queueing the acknowledgment's embedding behind the same request's
Qwen generation. A busy shared server can still cause selection fallback.

The one-second delayed-delivery rule remains. `acknowledgement_prepared` records selection metadata,
not a delivered utterance. Only `acknowledgement` records actual delivery. Studio keeps these separate
from inference tokens, model reasoning and final answers. The trace shows source, category,
similarity, margin, selection duration and fallback reason where retained. Metadata recording does
not retain acknowledgment wording or semantic selection metadata.

The provisional similarity 0.7/margin 0.03 thresholds control low-impact filler wording only and have
not been calibrated for general conversation classification. Wrong categories remain possible.
They must never control approvals, prices, tools, or executor reasoning mode. No model prompt or
negotiation policy was changed for this update. See the
[contextual acknowledgment report](contextual-acknowledgements-report.md) for preserved checks and
three live negotiation simulations.

## Reviewed hold fast path

Ten additional NegoCat-owned hold paraphrases now serve through the exact reviewed path, including
`Please wait a moment while I check.`. Case/whitespace normalization is limited to matching the
complete reviewed hold statement. No punctuation, changed terms or extra clauses are discarded.
These hits skip all inference; unmatched semantic neighbors remain shadow-only. This expands static
coverage and **does not enable automatic Apple-style dynamic promotion**. See the
[hold fast-path report](reviewed-hold-fast-path.md) for real timing and mixed-message regression tests.

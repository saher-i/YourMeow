# CacheCat implementation and verification

Date: November 29, 2026. This report distinguishes implemented controls, deterministic tests,
small live observations and work that remains disabled or unverified.

## Implemented

- Optional application-owned `yourmeow.cache.CacheCat`, injected into the existing LangGraph runtime.
- SQLite authoritative curated replies, review provenance, scope/history/expiry checks, exact aliases,
  source deletion and deletion tombstones. No automatic recording ingestion.
- Optional Qdrant cosine index and injected local HTTP embedder. Missing/unavailable cache services
  fail open to the existing runtime within a bounded lookup timeout. Cancellation propagates.
- Semantic lookup is **shadow-only**. It cannot directly serve an unseen request.
- Optional `JudgeCat` model-only adapter plus explicit off-path `review_pending()` idle drain. It
  requires separate request cache-write consent, rejects invalid/truncated output, never executes
  tools, never alters the current response, and does not retry. Automatic scheduling and Studio
  session mining/review administration are **not implemented**. JudgeCat is disabled by default.
- NegoCat owns five authored starter replies, base-prompt fingerprints, mode eligibility and neutral
  hold wording. No financial offer, tool output, customer approval or acceptance is reused.
- One delayed acknowledgment per streamed Negotiator request, after approximately one second
  without visible output: “Hmm, let me think for a moment.” It is a separate event/utterance,
  not a fabricated token, completed checklist item, final answer or additional inference call.
- Studio shows cache provenance/timing, preserves delivered acknowledgments on cancellation and
  refresh under Full recording, and keeps real inference usage/call counts distinct.
- Generic Studio resource lifecycle hook initializes application-owned resources in one event loop.
  Generic session deletion hooks remove derived cache data before source deletion/retention cleanup.
- Local wheels rebuilt and installed into both NegoCat environments. No commits or publication.

See [the public guide](cachecat.md) for the architecture diagram, API, ownership and privacy behavior.

## Actual live observations

Model: `mlx-community/bge-small-en-v1.5-4bit`, native BERT MLX, 384 dimensions, 512-token window.
Installed server: MLX Serve26.11.4 / MLX0.32.5. Observations are a few functional examples, not a
latency distribution, quality benchmark or evidence of statistically significant improvement.

| Check | Observed result | Client duration |
|---|---|---:|
| First BGE request before server rescan | HTTP503; “No default model configured” | 7.3ms |
| BGE batch after explicit registry rescan | HTTP200, three finite 384-dimensional vectors, 27 input tokens | 782.6ms |
| Index five authored starters into embedded local Qdrant | Completed | 372.8ms |
| Exact `hmm i can check, just a min` lookup | Hit: `Sure, take your time.`; no embedding required | 0.30ms |
| `Please wait a moment while I check.` | Shadow candidate, similarity0.9175; **no cached response served** | 3.31ms |
| `The offer is $72 for 24 months.` | Miss; highest candidate similarity0.5114; no cached response served | 3.38ms |
| Full recorded NegoCat exact-hold execution | Completed; zero router/executor/tool calls | 10.7ms |
| Uncached NegoCat representative greeting | Failed before generation; one failed executor attempt | 770.7ms |

The lookup durations include SQLite checks; embedding and index stage times are separately retained.
For the paraphrase they were2.60ms and0.22ms; for the monetary offer2.53ms and0.16ms.
An identical vector's cosine score was1.00000008 from floating-point rounding; scores are not
correctness probabilities. The0.9 shadow threshold is provisional, not calibrated for serving.
The index/search check used actual BGE vectors and actual embedded Qdrant, not synthetic vectors.

The live agent checks used separate new sessions and an isolated verification database. The exact
hold preserved one incoming representative statement and one final NegoCat statement. There were
no model-invocation records or invented usage for that cached response.

### Preserved live failures and compatibility findings

1. **Nomic GGUF is unsupported for embeddings in the installed server.** The user's observed
   `EmbeddingGgufFile` error explicitly said its GGUF engines generate text rather than embeddings.
   Source [embeddings.zig](https://github.com/ddalcu/mlx-serve/blob/v26.11.4/src/host/api/embeddings.zig)
   rejects engine-backed models without an MLX transformer before queueing work. A quantization
   choice does not establish endpoint compatibility. No engine workaround was implemented.
2. BGE was downloaded after headless-server startup. `POST /v1/models/rescan` added one model,
   avoiding a restart or persistent setting change. The pre-rescan503 is retained, followed by a
   separately identified post-rescan check. Startup now checks the exact registered embedding model
   and advertised capability, preventing reliance on this server's unknown-name default fallback.
3. BGE's converted checkpoint omitted `1_Pooling/config.json`. The server source
   [poolingFromDirName](https://github.com/ddalcu/mlx-serve/blob/v26.11.4/src/sdk/config/model.zig)
   selects CLS for BERT BGE-family checkpoint names; actual logs confirmed CLS selection.
   [BGE's model card](https://huggingface.co/BAAI/bge-small-en-v1.5) specifies CLS and normalization.
   No special retrieval instruction was added for symmetric short-request similarity.
4. A requested Arch-Router migration to MLX Serve was tried once. It returned
   `ProviderUnavailableError` in447.6ms. Server logs show the `.gguf`-suffixed **directory** was
   passed as a model file and failed its magic read; this does not prove GGUF chat is unsupported.
   At the user's subsequent instruction, the default was restored to LM Studio1234. No second
   router/fallback model was added. The unsuccessful attempt is preserved.
5. For the uncached greeting, LM Studio routing was unavailable and Adaptive conservatively
   selected thinking ON. Qwen then failed MLX Serve's memory preflight: roughly7.2GB needed,
  6.7GB available. The server tried evicting its idle BGE model (about0.02GB) and still refused.
   These are engine-internal load attempts, not extra YourMeow model invocations. No memory guard
   was bypassed, apps closed, persistent settings changed, or failed user turn silently rerun.
6. Initial BGE cold-loading logged repeated `expected a non-empty mlx_array` warnings while
   returning finite, distinct, normalized vectors successfully. Warm requests returned usable vectors.
   The warning's cause was not established; this check does not certify the entire engine.

Consequently, full live Qwen answer quality and live acknowledgment timing remain **unverified in
this environment state**. The failed run ended before the one-second acknowledgment delay.
Browser/mocked integration verifies delayed display, cancellation, retry behavior and restoration.
Do not infer that the new cache fixes grounding, tool behavior or expensive uncached Qwen inference.

## Artifacts

All under [`docs/examples/cachecat/v1`](examples/cachecat/v1):

- `bge-embeddings-attempt1.json`: original pre-rescan503.
- `mlxserve-rescan.json` and `mlxserve-models.json`: actual registration evidence.
- `bge-embeddings-after-rescan.json`: exact batch input, actual vectors, usage and elapsed time.
- `bge-cache-lookups.json`: exact inputs, candidate scores, lookup outcomes and stage timings.
- `arch-router-mlxserve-greeting.json`: unsuccessful experimental router configuration and trace.
- `live-agent/observations.json`: both isolated agent outcomes, exact final result and elapsed time.
- `live-agent/exact-hold-session.json`, `live-agent/uncached-greeting-session.json`: full M4 exports.
- `engine-evidence.txt`: selected relevant source/server observations, without credentials.
- Verification SQLite databases remain local artifacts; the user's real session database was not used.

Historical results were not rewritten. No model-generated output was replaced with an expected answer.

## Screenshots

These are actual browser-rendered **deterministic fixture** screenshots, not live Qwen evidence:

![Exact cache provenance in Studio](screenshots/cachecat-exact-fixture.png)

![Acknowledgment before the final fixture response](screenshots/cachecat-acknowledgement-fixture.png)

The browser test also refreshed the saved chat and checked cache source and delivered acknowledgment
restoration. Existing tracked milestone screenshots were restored after browser tests generated theirs.

## Verification

Actual results:

| Check | Result |
|---|---|
| YourMeow Python3.13, optional Qdrant installed | 403 passed, 1 skipped |
| YourMeow Python3.11, optional Qdrant not installed | 402 passed, 2 skipped |
| Base dependency isolation | 47 passed, 47 skipped |
| NegoCat primary environment | 59 passed |
| NegoCat wheel environment | 59 passed |
| Frontend unit tests | 68 passed |
| Offline browser tests | 18 passed |
| Frontend production build and Prettier | Passed; existing bundle-size advisory |
| YourMeow Ruff lint/format | Passed |
| NegoCat Ruff lint and changed-file formatting | Passed |
| NegoCat full-tree formatting | Flags an unchanged pre-existing blank-line issue in `tests/test_negotiation_timeout_fixtures.py`; left untouched |
| Wheel builds / installed-file comparisons / pip checks | Passed |

No opt-in live browser suite was claimed. The live checks above used the API and M4 SessionService.
The optional Qdrant adapter was exercised with the actual installed client on Python3.13; its
Python3.11 optional-dependency skip is additional to the pre-existing skip.

 Focused coverage includes review/scope/
expiry isolation, alias invalidation, stale vector rejection, in-flight source deletion, actual embedded
Qdrant filtering, local embedding validation, non-blocking failures, cache hits bypassing inference,
accurate history, one acknowledgment across tool loops and same-settings timeout retry, cancellation,
overall deadlines, Full/Metadata/Off recording, resource lifecycle and another generic Notebook agent.

Frontend tests cover separate acknowledgment/cache state, cancellation and provenance rendering.
The new browser check covers actual UI display, zero fake invocation cards and Full-mode refresh.
Its first version leaked a saved fixture session; cleanup fixed isolation without weakening assertions.

## Reproduction and manual testing

```bash
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/python -m pytest -q
.venv311/bin/python -m pytest -q
.venv-base/bin/python -m pytest -q
.venv/bin/ruff check yourmeow tests
.venv/bin/ruff format --check yourmeow tests
.venv/bin/python -m build --wheel

cd /Users/kitty333/Desktop/YourMeow/apps/studio
npm test
npm run build
npm run test:e2e
npm run format:check

cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python -m pip install --force-reinstall --no-deps /Users/kitty333/Desktop/YourMeow/dist/yourmeow-0.1.0-py3-none-any.whl
.venv/bin/python -m pip install '/Users/kitty333/Desktop/YourMeow/dist/yourmeow-0.1.0-py3-none-any.whl[cache]'
.venv/bin/python -m build --wheel
.venv/bin/python -m pip install --force-reinstall --no-deps dist/negocat-0.1.0-py3-none-any.whl
.venv/bin/python -m pytest -q
.venv/bin/python -m pip check
.venv/bin/python examples/verify_cachecat.py --output /tmp/negocat-cache-check
# Optional real local inference; a NEW output path is required:
.venv/bin/python examples/verify_cachecat.py --live --output /tmp/negocat-cache-live-check
```

Build frontend assets **before** backend/browser checks; don't remove/rebuild `dist` while Studio
checks are serving it. The verification script does not retry unsuccessful runs or overwrite outputs.

Launch Studio with native BGE shadow lookup:

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --provider mlxserve --tool-calling structured \
  --session-db ~/.yourmeow/sessions.sqlite3 \
  --embedding-model mlx-community/bge-small-en-v1.5-4bit \
  --embedding-dimensions 384 --cache-collection bge-small-v15-4bit-384-similarity-v1
```

Open http://127.0.0.1:8000. MLX Serve11234 supplies Qwen and BGE. LM Studio1234 supplies Arch-Router.
Omit the three embedding flags for exact caching only. `--no-cache` and `--no-acknowledgements`
independently disable the two features. Optional PlanCat remains off; Adaptive and explicit overrides
are preserved. Existing missing-router fallback is thinking ON, with no added model fallback.

In Negotiator Mode, use the normal reviewed JSON brief. Send `hmm i can check, just a min` to see
an exact neutral hold without inference. Send a new offer to exercise the normal tools and delayed
acknowledgment. An unseen hold paraphrase is shadow-only and therefore still invokes the executor.
Choose Full recording to inspect/restore permitted text; Metadata does not retain acknowledgment text.

## Remaining work and implications

- Useful coverage requires deliberate seed review; five starters will not accelerate most offers.
- Semantic serving and a production asynchronous judge worker require quality/resource evaluation.
  JudgeCat's adapter is implemented, but no automatic judge is running and no model-generated
  promotions were enabled for NegoCat. Threshold calibration is not complete.
- Embedded Qdrant is for one owning process; use a local Qdrant server for concurrent CLI/Studio
  processes. SQLite is local plaintext. Best-effort recording redaction is not an execution boundary.
- No response-cache speedup is claimed for cache misses or complete negotiations. No P50/P95/P99
  campaign was run. First-load and warm lookup observations must not be conflated.
- Restore sufficient memory before another real Qwen check; do not bypass inference memory guards.
- For future voice, distinguish time-to-acknowledgment, first substantive text and final completion.
  A filler must not be counted as model TTFT or task success. No voice/telephony was implemented.
- No training, MeowEval/JudgeCat evaluation campaign, custom KV cache or inference-engine optimization
  was added. Cache records are not automatically valid preference/DPO pairs.

## Files changed

YourMeow:

- `yourmeow/cache/{__init__,models,store,service,judge,embeddings,qdrant}.py` (new).
- `yourmeow/runtime/{graph,models}.py`: optional cache boundary and acknowledgment event/lifecycle.
- `yourmeow/sessions/{recorder,service}.py`, `yourmeow/studio/{server,sessions}.py`: recording, resource/deletion hooks.
- `apps/studio/src/{App.tsx,types.ts,state.ts,state.test.ts}` and
  `apps/studio/src/components/{Trace.tsx,Trace.test.tsx,ExecutionStatus.tsx}`.
- `tests/test_cachecat.py`, `tests/test_cache_runtime.py`, `tests/test_cache_recording.py` (new);
  `tests/fixtures/studio_host.py`, `apps/studio/e2e/{cache,offline}.spec.ts`.
- `pyproject.toml`, `README.md`, `docs/engineering-lessons.md`, `docs/cachecat.md`, this report,
  new local screenshots and `docs/examples/cachecat/v1` verification artifacts.

NegoCat:

- `negocat/cache.py`, `negocat/data/cache_seed.json`, `tests/test_cache.py`,
  `examples/verify_cachecat.py` (new).
- `negocat/agent.py`, `examples/studio.py`, `pyproject.toml`, `README.md`.

Both working trees were clean at the start. They now contain the above uncommitted changes and
new artifacts. No branch switch, reset, commit, push, release, public deployment, historical database
migration or model/server source patch was performed. Existing tracked screenshots were preserved.

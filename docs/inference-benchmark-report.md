# M4.6 inference benchmark report

Measured locally on 2026-11-27. Raw, machine-readable observations are under [examples/inference/m46-2026-11-27](examples/inference/m46-2026-11-27). Historical reliability results were preserved. No prompts, tool descriptions, scoring rules or persistent inference-server settings were changed. The user authorized ordinary JIT model switching; no explicit model unload, server restart, model download or paid request was performed.

## Environment and method

Apple M5 MacBook Pro Mac17,2: 10 CPU cores, 10 GPU cores, 16GiB unified memory, Metal 4, macOS 26.3. LM Studio 0.4.27+2 selected `mlx-llm-mac-arm64-apple-metal-nax-advsimd@1.15.2`. Both target models use MLX, not the separately installed llama.cpp engine. Liquid is 8bit (~1.25GB on disk); Qwen is 4bit (~5.98GB on disk). Both loaded instances advertised context 8192 and parallel 4. Only these quantizations were listed locally. Disk size is not runtime memory use.

Python 3.13.12 and 3.11.15; LiteLLM 1.106.12, LangGraph 1.2.24, Pydantic 2.14.4, httpx 0.28.1; optional psutil 7.2.2 on 3.13. Full allowlisted metadata is in `environment.json`; device serials, UUIDs, credentials and hidden reasoning were excluded.

Quality runs used the existing 18 cases, current combined prompt/tool descriptions (experiment D), temperature 0, maximum output 512, timeout 60, one pass per configuration and no automatic retries. The diagnostic proxy captured only allowlisted normalized request fields. Messages and tool definitions were checked identical between Qwen default and off. Sampling settings were the intended changed variable; provider template token counts can differ.

Profiling used `cases.json`: short and long synthetic contexts, with/without a synthetic arithmetic tool, streaming/non-streaming, temperature 0, maximum output 128, one excluded warmup per condition and three measured repetitions. Tools were only proposed, never executed in these model-only benchmarks. Requests were sequential except the explicit concurrency experiments. The long context repeats 180 reference sentences; exact input and observed token counts are retained. This small matrix is not a production workload or statistically reliable tail-latency study. Warmup/cache state and ambient application activity can affect results; configurations ran in blocks rather than randomized interleaving.

## Fresh quality baseline and optimized comparison

| Metric | Liquid default | Qwen default | Qwen thinking off |
|---|---:|---:|---:|
| Cases / provider errors | 18 / 0 | 18 / 0 | 18 / 0 |
| Median completion latency | 582.4ms | 7897.3ms | 2331.7ms |
| Mean prompt tokens | 1212.9 | 1309.1 | 1311.1 |
| Mean completion tokens | 51.9 | 221.7 | 61.9 |
| Mean reported reasoning tokens | 0 | 150.9 | 0 |
| Strict tool selection | 14/18 | 14/18 | 15/18 |
| Expected-tool arguments correct | 9/9 | 5/9 | 6/9 |
| Unnecessary calls / no-tool cases | 4/9 | 0/9 | 0/9 |
| Unsupported calls / requested calls | 4/13 | 0/5 | 0/6 |
| Relevant clarification, manual inspection | 2/6 | 6/6 | 6/6 |

The Qwen median reduction was about 70.5% in this run. This reaches the aspirational 2–3 second median on this development set, not a latency guarantee. Argument correctness includes missed expected tool calls as failures, not merely malformed generated calls. Strict selection requires the expected tool; answering a calculation in text can fail that metric even if the text is correct. Clarification means a relevant request for missing goals/amounts on the six missing-information cases; it is transparent inspection, not an LLM judge. Full outputs remain in each `D.jsonl`.

Remaining behavior: Qwen off directly answered some savings/budget questions instead of using the expected tool; those remain scoring failures. Liquid reproduced invented zero targets and invented amounts. Final response correctness and end-to-end task success are **not measured by the model-only 18-case run**; they remain null in the existing scorer. The separate live Studio calculation verified a real two-model-call tool loop and a correct $25/$300 final answer. No general quality guarantee follows from these observations.

## Client median profiling matrix (milliseconds)

Each cell has n=3; P95/P99 and individual samples are in each `results.json`.

| Condition | Liquid default | Qwen default | Qwen off |
|---|---:|---:|---:|
| Short non-streaming | 47.9 | 4594.5 | 203.0 |
| Short streaming total | 49.4 | 4772.2 | 205.4 |
| Short first visible text | 45.4 | 4752.1 | 203.1 |
| Long non-streaming | 87.1 | 5294.0 | 282.5 |
| Long streaming total | 93.1 | 5378.8 | 275.7 |
| Long first visible text | 85.3 | unavailable | 273.5 |
| Tool non-streaming | 213.8 | 3082.5 | 1761.3 |
| Tool streaming total | 210.6 | 3329.8 | 1659.6 |
| First tool delta | 196.0 | 2255.7 | 652.7 |

**Important:** Qwen default long requests exhausted the 128-token budget in reasoning and returned no visible text (finish reason `length`). They are retained as actual truncated completions, not successful useful answers. This comparison measures overhead under a common cap; it does not prove equivalent output quality. The separate 512-token quality regression addresses behavior more realistically. Streamed text is still provisional under M3.

## Independent optimization findings

### A. Thinking

Qwen's native catalogue advertised off/on with default on. A small same-input probe returned 113 reasoning tokens by default. `chat_template_kwargs.enable_thinking=false` was accepted but still returned 113 reasoning tokens: **ineffective**, not adopted. `reasoning_effort="off"` was rejected. `reasoning_effort="none"` returned zero reasoning tokens and a short visible answer; explicit `"high"` returned 113. The generic control now verifies advertised capabilities then maps off/on to none/high. Provider defaults remain unchanged. A reported zero count is observable evidence, not access to private engine internals.

The first optimized evaluation failed 18/18 at capability discovery because the diagnostic proxy originally forwarded POST completions but not GET catalogue requests. Those failed observations remain in `qwen-off/`. Fixing the proxy (not the model configuration or scorer) produced the separately named `qwen-off-verified/` batch. This is a measurement harness failure, not a quality regression; no outputs were silently retried until successful.

### B. Residency and first-use effects

JIT unload-previous was enabled in server settings with a 3600-second default TTL. Nevertheless, catalogue observations during this experiment reported **both target models loaded**. `residency.json` retains four model-switch pairs, each followed by an identical repeat:

| Model / pair | First request | Immediate repeat | Reported resident before pair |
|---|---:|---:|---|
| Liquid 1 | 4917.2ms | 52.1ms | yes |
| Qwen 1 | 13189.7ms | 343.8ms | yes |
| Liquid 2 | 242.9ms | 53.7ms | yes |
| Qwen 2 | 191.8ms | 190.6ms | yes |

These are not controlled cold-load measurements. Loading, paging, cache initialization and contention are plausible contributors, but no server breakdown establishes their contributions. No explicit unload/OS cache flush was performed. Keep model residency stable for voice; first-use spikes remain a practical limitation.

### C. Prefix/KV reuse and history

Repeated identical warm requests are in the main matrix. Shared-prefix variants had medians 283.9/277.5/274.8ms; changed-prefix variants 275.8/280.2/298.1ms (n=3 each, Qwen off). No clear shared-prefix advantage was established. Cache-hit/token statistics were absent, so this does not verify a KV-cache hit or miss. Response caching is disabled. `growing-history.json` preserves separate 0/4/12-turn synthetic contexts and their measured token/latency changes. Stable request ordering remains unchanged; no prompt compression was adopted.

### D. Prefill batching/microbatching

Not tuned: selected models use the packaged MLX engine. Documented llama.cpp `eval_batch_size`, flash attention and GPU load keys are not evidence of MLX support. MLX-LM exposes internal batching controls, but a verified LM Studio request-level equivalent was not established. Changing persistent engine settings was not authorized. No GPU batching code was added to YourMeow.

### E. Concurrency

Four short measured Qwen-off requests per level after one warmup: concurrency 1 gave 188.3ms median and 5.26 completed requests/s; concurrency 2 gave 377.5ms and 5.22 requests/s. This workload did not gain aggregate throughput and doubled per-request latency. Catalogue `parallel=4` indicates a configured limit, not proof of effective continuous batching or separate queue timing. Concurrency 4 was not attempted: observed available memory was around 2.5GB and swap usage around 18.3GB. This is a cautious hardware limit, not a measured OOM. No application scheduler was introduced.

### F. Prompt/schema overhead

The exact short, long, tool and growing-history contexts are preserved with fingerprints and reported token counts. Tool schemas and history add input and can change generation behavior, so their total latency difference is not isolated prefill time. The native v0 diagnostic reported TTFT 137ms, generation time 40ms and 51.0 tokens/s for one Qwen-off probe; no prefill/decode split, queue time or cache stats was returned. No server-side timing was fabricated from total duration.

### G. Quantization/Metal/memory

The selected runtime metadata identifies the M5 Metal engine; no GPU offload setting was changed. Only Liquid 8bit and Qwen 4bit were available, so there is no alternative-quantization A/B result. System available memory/swap and client RSS were sampled. GPU allocation and total server unified-memory attribution remain unavailable; client RSS must not be used as a substitute. Memory pressure is an observation, not a proven sole explanation for slow inference.

### H. Speculative decoding

Not benchmarked: no verified compatible draft model and enabled engine path were established. Other installed models are not automatically compatible drafts. No downloads or unsupported approximations were introduced.

## Profiling overhead

Deterministic MockBackend, ten excluded warmups, 1000 direct and ordinary profiled requests; memory mode 100 requests:

| Boundary | Median | P95 |
|---|---:|---:|
| Direct | 14.375µs | 17.042µs |
| Profiling, no memory | 18.833µs | 26.333µs |
| Profiling with boundary memory samples | 101.375µs | 122.000µs |

Approximate median added overhead: 4.46µs without memory, 87µs with sampling. This is one local synthetic baseline, not a production voice guarantee. Short mock requests do not exercise periodic sampling during a long inference. M4 awaited recording overhead remains a separate cost. Raw results: `overhead.json`.

## Implementation, verification and UI

The public API and metric definitions are in [inference-optimization.md](inference-optimization.md). New `yourmeow/inference` modules provide typed measurements, optional memory sampling, capability discovery, a composable ProfilingBackend and finite benchmarks. LiteLLM normalizes numeric provider metrics and streaming timestamps. Existing RuntimeEvent → SessionRecorder → invocation records carry optional measurements; no SQL migration or second recorder was introduced. Studio adds discovered thinking controls and expandable Inference Metrics while retaining the monochrome layout. NegoCat only adds an evaluation flag and a consumer regression test; prompts/tools are unchanged.

Live Playwright verified Qwen-off selection, actual calculate_savings execution, $25/$300 result in the next model invocation, two model calls, zero reported reasoning tokens, a correct final response and setting restoration after refresh. The first model call in that UI run took 12.86s and total run 15.60s despite off; this first-use spike is preserved in the screenshot and must not be confused with the warm medians. Verification used a dedicated temporary SQLite database and deleted its test session.

Actual screenshots (ignored local artifacts): [settings](screenshots/m46-thinking-settings.png), [expanded metrics](screenshots/m46-inference-metrics.png). Existing offline browser coverage verifies dark/mobile layouts; the new section has unit coverage for missing metrics, numeric zero and source labels.

Verification command results are updated below after final checks. No claim of live Ollama/cloud optimization is made. Cancellation and timeouts retain deterministic regression coverage; server-side inference cancellation remains independently unverified.

## Reproduce and M5 recommendations

```bash
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/python -m examples.inference_benchmark --model qwen/qwen3.5-9b \
  --thinking off --cases docs/examples/inference/m46-2026-11-27/cases.json \
  --max-tokens 128 --memory --output /tmp/new-m46-profile
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3 \
  --provider lmstudio --model qwen/qwen3.5-9b --base-url http://127.0.0.1:1234/v1
```

Open `http://127.0.0.1:8000`; select Thinking off explicitly in Settings. No optimization is silently enabled. For quality reproduction copy the preserved `baseline.json` to a new directory then run `examples/evaluate_reliability.py --experiments D --model qwen/qwen3.5-9b --thinking off --output NEW_DIRECTORY`, followed by `--summarize`.

For M5, prefer measured first-visible-text over first frame, keep model residency predictable, benchmark a realistic voice response budget, preserve provisional/final boundaries and cancellation, and revisit recording backpressure. Re-test off on a held-out quality set before selecting it as a deployment default. More models, quantizations and engine settings require separate controlled experiments; the current small development set cannot establish general reliability.

## Final executed checks

| Command / environment | Actual result |
|---|---|
| `.venv/bin/python -m pytest -q` (3.13.12) | 176 passed, 1 skipped, 3.26s |
| `.venv311/bin/python -m pytest -q` (3.11.15) | 176 passed, 1 skipped, 3.70s |
| `.venv-base/bin/python -m pytest -q` | 29 passed, 32 skipped; optional dependencies absent |
| NegoCat `.venv/bin/python -m pytest -q` | 13 passed, 2.23s |
| NegoCat `.venv-wheel/bin/python -m pytest -q` | 13 passed, 2.35s |
| Studio `npm test` | 43 passed |
| Studio `npm run test:e2e` | 9 offline browser tests passed |
| Existing opt-in live browser tests, Liquid | 2 passed, 15.0s |
| New opt-in Qwen thinking/metrics browser test | 1 passed, 19.5s |
| Ruff lint and formatting, both repositories | passed |
| Studio Prettier and production build | passed |
| Both local Python sdist/wheel builds | succeeded; regular wheels reinstalled in both NegoCat environments |
| `pip check`, framework and both NegoCat environments | no broken requirements |
| Base import / profiler without optional LLM or memory dependencies | succeeded |

NegoCat imported the updated framework from `.venv/lib/python3.13/site-packages/yourmeow/__init__.py`; no sys.path workaround was added. One intermediate Python run collided with a simultaneous Vite build deleting `dist/assets`; serial final verification passed. This was a verification ordering issue, not a model failure.

Growing-history streaming medians were 191.9ms (0 prior turns), 293.8ms (4) and 298.6ms (12), n=3 each. These warm observations do not isolate cache behavior.

For new live coverage use an isolated Studio database and:

```bash
STUDIO_LIVE=1 STUDIO_INFERENCE=1 STUDIO_LIVE_URL=http://127.0.0.1:8010 \
  npm run test:e2e -- --grep 'inference thinking'
```

The test is explicitly opt-in and expects a thinking-capable model configured by the host. It records synthetic verification data, then deletes the test session. Existing live tests remain separately opt-in. CI remains offline.

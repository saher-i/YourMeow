# M4.8.4 Task3 — automatic cache investigation

## Finding

**Automatic prefix KV reuse already works for the installed LM Studio/MLX structured-output path.**
No custom KV cache, response cache, cache reset, model unload or persistent server-setting change
was implemented. This is supported by engine log counters, not inferred from faster responses.

The official [MLX agentic-workloads article](https://lmstudio.ai/blog/mlx-engine-agentic-workloads)
describes prefix restoration/checkpointing. The inspected installed
`mlx_engine/model_kit/batched_vision/prompt_cache/coordinator.py` chooses the longest reusable
hot/disk prefix and logs hit/miss token counts. [Upstream source](https://github.com/lmstudio-ai/mlx-engine/blob/main/mlx_engine/model_kit/batched_vision/prompt_cache/coordinator.py).
The test establishes cache reuse, not whether each hit came from memory or disk.

## Controlled method

- Existing Qwen3.5-9B MLX4bit, context8192, same loaded model/engine throughout.
- Temperature0, thinking explicitly OFF, max output96, timeout180s, streaming, sequential requests.
- One excluded warmup; first new prefix, repeat with different user message, modified-prefix control,
  and two growing-conversation requests, for native and structured protocols.
- Synthetic static reference text makes native/structured first prompts nearly equal:3932 vs3920
  provider-reported input tokens. Output protocols differ:2 vs13 tokens, so total-latency differences
  are not pure prefill or grammar overhead measurements.
- Diagnostic-only nonce isolates new prefixes. The control changes the leading application prefix;
  native still shares256 host/template tokens. It is a partial cache-miss control, not a model cold load.
- Existing `ProfilingBackend` measures request/stream timing. No new profiling or caching subsystem.
- Server log windows require exactly one completion POST and one cache line; ambiguous/missing windows
  return unknown counts. Only numeric cache lines are retained, not unrelated transcripts.
- All prompts fit the loaded context with their output reservation. No truncation/cache reset was used.

## Actual prefix-cache samples

Cached/uncached counts below are **provider-reported engine-log evidence**. First-token and total
seconds are **client-measured**. The first structured token here is JSON protocol text, not final
user-visible prose. API cached-input-token and prefill-duration metrics were unavailable throughout.

| Case | Cached | Uncached | API input tokens | First token seconds | Total seconds |
|---|---:|---:|---:|---:|---:|
| native-prefix-a/first | 256 | 3675 | 3932 | 4.458 | 4.465 |
| native-prefix-a/repeated-different-user | 3840 | 91 | 3932 | 0.354 | 0.358 |
| native-prefix-b/modified-prefix | 256 | 3675 | 3932 | 4.339 | 4.344 |
| native-prefix-b/growing-one | 3840 | 109 | 3950 | 0.338 | 0.342 |
| native-prefix-b/growing-two | 3840 | 127 | 3968 | 0.314 | 0.320 |
| structured-prefix-a/first | 0 | 3919 | 3920 | 4.853 | 5.187 |
| structured-prefix-a/repeated-different-user | 3840 | 79 | 3920 | 0.449 | 0.778 |
| structured-prefix-b/modified-prefix | 0 | 3919 | 3920 | 4.740 | 5.069 |
| structured-prefix-b/growing-one | 3840 | 105 | 3946 | 0.452 | 0.780 |
| structured-prefix-b/growing-two | 3840 | 131 | 3972 | 0.500 | 0.826 |

The coordinator excludes the last token from its prefill total, so cached+uncached equals API input
minus1 in these samples. The repeated and growing structured requests restored3840 tokens; changing
the prefix returned that count to0. Native repeated/growing requests restored3840 instead of256.
That is direct cache-hit/miss evidence. Latency supports the observation but is not its sole basis.
These are small controlled samples, not P50/P95/P99 estimates or a production voice benchmark.

The warmup took22.759s and is retained separately. The model was already resident; this cannot be
labelled model-loading time. No model-residency experiment or unload/reload was performed.

## Compiled grammars are separate from KV cache

Installed `mlx_vlm/structured.py` caches its llguidance tokenizer by tokenizer identity. However,
`build_json_schema_logits_processor` constructs a new JsonCompiler and calls compile(schema_text)
for each request. The processor sets up new LLMatcher state for that request. There is no explicit
schema-fingerprint → compiled-grammar cache in this inspected Python integration.

[Structured processor source](https://github.com/Neywa-Labs/mlx-vlm/blob/main/mlx_vlm/structured.py).
Exact installed snippets/hashes are in `cache-v1/engine-source-evidence.json`. A new compiler call is
observable from the integration source; this does not rule out undocumented/native internal caches.
Tokenizer reuse must not be described as compiled-schema reuse.

Six small schema probes held the prompt fixed: three identical schemas followed by three schemas
with different alternate enum values, while requesting the same ACK output. Actual measurements:

| Schema case | Cached tokens | First token seconds | Total seconds |
|---|---:|---:|---:|
| grammar/same-1 | 0 | 0.701 | 0.786 |
| grammar/same-2 | 256 | 0.387 | 0.470 |
| grammar/same-3 | 256 | 0.376 | 0.461 |
| grammar/changed-4 | 256 | 0.381 | 0.466 |
| grammar/changed-5 | 256 | 0.381 | 0.467 |
| grammar/changed-6 | 256 | 0.387 | 0.472 |

Warm same/changed requests both took roughly0.46–0.47s. This does **not** prove grammar reuse or
negligible compilation cost: no per-request compiler/matcher timing or cache-hit telemetry is
exposed. The first schema request also lacked a cached prefix, confounding its longer time.
`grammar_compile_seconds` remains null, not an estimate fabricated from end-to-end duration.

## What YourMeow benefits from

- Canonical serialization and sorted tool ordering make the action protocol/schema deterministic.
- Static protocol/tool text precedes agent instructions and request-specific context; history and
  tool results form changing suffixes. A consumer's static agent-prompt beginning is also reusable.
- The engine automatically reuses an unchanged available prefix. Tool availability/schema changes
  after a validation failure correctly change the request; stale definitions are never reused.
- LiteLLM `caching=False` disables response caching, not the independent LM Studio KV cache.
- Current API usage omitted cached-token details; diagnostic log evidence is kept distinct from
  API InferenceMetrics rather than substituting zero or silently creating production telemetry.
- Prefill duration/throughput, queue time, model-load time and isolated grammar-compilation time were
  unavailable. No total-minus-decode approximation was substituted.

## Privacy and limitations

Application recording policies do not configure the inference engine's existing memory/KV/scratch
cache lifetime. Full/metadata/off refer to YourMeow's session recording. The engine is a separate
local component; deleting an application session is not a promise to purge provider cache state.
No provider privacy/cache setting was changed by these probes.

Only sequential short-output text requests at this context length were tested. Concurrent cache
behavior, cache eviction, unloading, restart persistence, very long histories and vision inputs
were not tested. The test does not establish deterministic latency or safe cache behavior for every
model/engine. No custom cache or broad conversation profiling campaign is justified by these results.

## Reproduce

```sh
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/python -m examples.probe_prompt_cache \
  --model qwen/qwen3.5-9b --output /private/tmp/m484-cache-new
```

LM Studio must already be running with the existing model. The optional `--server-log PATH`
selects the existing log; the script does not enable logging or alter settings. A fresh output
directory/nonce avoids overwriting evidence. Inspect `results.json`, `manifest.json` and the
fingerprinted source evidence under `docs/examples/constrained-tools/cache-v1/`.

Recommended next steps: retain deterministic prefixes, investigate/fix the provider's structured+
thinking interaction before relying on Adaptive structured mode, and request explicit compilation
telemetry upstream if later evidence shows that cost matters. Do not add a competing KV-cache layer.

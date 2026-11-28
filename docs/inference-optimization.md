# Local inference profiling

YourMeow measures requests; LM Studio and its inference engine own loading, GPU execution, batching and KV caches. Profiling does not change prompts, execute tools, cache responses or add a second runtime loop.

## Installation and API

`pip install ".[llm,inference]"` adds LiteLLM and optional psutil memory sampling. Profiling without memory sampling requires no additional dependency. Base imports do not import LiteLLM or psutil.

```python
from yourmeow import AgentConfig, ModelConfig, Message, InferenceOptions
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.inference import ProfilingBackend, profile

backend = LiteLLMBackend(max_retries=0)
config = AgentConfig(
    name="Notebook",
    model=ModelConfig(
        provider="lmstudio",
        name="your-loaded-model",
        base_url="http://127.0.0.1:1234/v1",
    ),
)
# Async context: no tools are executed by this model-only API.
sample = await profile(
    backend, config=config, messages=[Message(role="user", content="Hello")], streaming=True
)
print(sample.metrics)
await backend.aclose()
```

Wrap any ExecutionBackend in `ProfilingBackend(backend, memory=True)` and inject it into an agent to use the same measurements with LangGraph and SessionRecorder. The wrapper borrows the backend unless `owns_backend=True`. Cancellation propagates and early stream closure closes the inner iterator. Errors propagate through the wrapper; the finite `profile()` benchmark helper instead returns a failed sample with only the exception category. Cancellation is never converted to a successful sample.

`run_benchmark(backend, cases, warmups=1, repeats=3, concurrency=1)` accepts `BenchmarkCase` records. Warmups are retained separately. Groups report nearest-rank P50/P95/P99, source and sample count; failed requests are counted separately. With three samples P95 and P99 are simply the maximum, not reliable tail estimates. Concurrency is a finite benchmark semaphore, not a production scheduler.

## Explicit thinking control

`ModelConfig(inference=InferenceOptions(thinking="off"), ...)` is opt-in. Unset preserves existing behavior. Currently only LM Studio is verified: its native model catalogue must advertise the requested mode. Off maps to OpenAI-compatible `extra_body.reasoning_effort="none"`; on maps to `"high"`. The capability cache is per connector, bounded to 64 entries with a 60-second TTL. Other providers reject these explicit settings rather than silently passing unsupported parameters.

Studio discovers capabilities for the selected model and offers a Thinking mode dropdown only when supported. Settings affect subsequent invocations. Changing model, provider or endpoint clears the previous inference override. Server-owned credentials are never sent to the browser. A model's advertised capability and an accepted parameter do not prove effective engine behavior: inspect the separately recorded observation. Existing model defaults are unchanged.

## Measurement semantics

Each measurement carries value, unit and source (`client_measured`, `provider_reported`, `estimated`). Missing measurements are absent and render as unavailable. No server prefill, queue or decode breakdown is inferred from client total time.

- End-to-end: monotonic request boundary through completed response, including capability discovery when required. Wrapper setup/cleanup and initial memory-sampler setup are outside this timing; benchmark batch wall time includes overhead.
- First stream event: first raw provider frame in LiteLLMBackend, including role/usage frames; a generic wrapper can only observe the first public StreamEvent.
- First token: first observable token-bearing chunk, which can be reasoning, text or tool data. This is not a server-side token timestamp. Hidden reasoning content is discarded.
- First visible text: first non-whitespace text delta. Tool-only responses need not have one. Text remains provisional under the existing runtime contract.
- First tool delta: first tool-call fragment, including ID-only fragments.
- Provider timing: allowlisted numeric stats only. Ollama native nanosecond durations are converted only if returned. Throughput calculated from reported count/duration is labeled estimated.
- Tokens: prompt/output/reasoning/cached-input counts only when returned. Reasoning counts may overlap completion counts; never add them together. Existing TokenUsage aggregation is unchanged.
- Memory: explicit psutil sampling every 100ms, plus start/end samples. RSS is process resident memory, not GPU/unified allocator memory. Peaks are sampled peaks, not guaranteed instantaneous maxima. Optional explicit process IDs are summed; child discovery and process command lines are not collected. Short requests may have only boundary samples. GPU memory stays unavailable unless actually exposed.

## Recording and privacy

AgentResponse and RuntimeEvent have optional `inference_metrics`; M4 invocation records reuse that field without a new database table or migration. Older records remain valid. Numeric metrics may be retained in metadata mode; inputs and outputs retain existing recording restrictions. Off remains nonpersistent. Hidden reasoning text, raw SDK objects and raw exceptions are not stored. Benchmark samples retain a context fingerprint and redacted model configuration; output retention requires `--include-response`. Fingerprints are not anonymization.

## Reproduce

From the framework checkout (module invocation also avoids the known local editable-install issue):

```bash
.venv/bin/python -m examples.inference_benchmark \
  --model qwen/qwen3.5-9b --thinking off --max-tokens 128 \
  --cases docs/examples/inference/m46-2026-11-27/cases.json \
  --warmups 1 --repeats 3 --memory --output /tmp/new-inference-results
```

Output directories must be new; prior observations are not overwritten. The CLI permits only local endpoints, never downloads or starts servers, and never explicitly unloads models. LM Studio JIT behavior can nevertheless change residency; obtain authorization before experiments where eviction matters.

## Engine controls and limits

Prefill batch size, microbatching, continuous batching, GPU offload, KV quantization and speculative decoding belong to the engine. Documentation of an MLX-LM Python option does not establish that LM Studio exposes it. M4.6 does not change persistent server settings or pretend to configure unsupported controls. Response caching remains disabled; KV reuse is distinct from returning a cached completion. See the [actual benchmark report](inference-benchmark-report.md).

Official references: [LM Studio OpenAI compatibility](https://lmstudio.ai/docs/developer/openai-compat), [native chat](https://lmstudio.ai/docs/developer/rest/chat), [model listing](https://lmstudio.ai/docs/developer/rest/list), [v0 API](https://lmstudio.ai/docs/developer/rest/endpoints), [LiteLLM completions](https://docs.litellm.ai/docs/completion/input), [MLX-LM](https://github.com/ml-explore/mlx-lm).

## M4.6.1 follow-up

Invocation metrics optionally retain `requested_thinking` separately from provider-reported reasoning-token observations. Older records leave it unavailable. The [adaptive phase experiment](adaptive-reasoning-benchmark-report.md) is historical and its implementation is now archived. Active evaluation uses [independent invocation replay](offline-reasoning-evaluation-report.md); no adaptive routing is enabled.

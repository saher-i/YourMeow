import type { InferenceMetrics as Metrics } from "../types";

const groups: Record<string, string[]> = {
  "Client timing": [
    "end_to_end_seconds",
    "first_stream_event_seconds",
    "first_token_seconds",
    "first_visible_text_seconds",
    "first_tool_delta_seconds",
  ],
  "Provider timing and throughput": [
    "provider_ttft_seconds",
    "prefill_seconds",
    "decode_seconds",
    "generation_seconds",
    "model_load_seconds",
    "queue_seconds",
    "prefill_tokens_per_second",
    "decode_tokens_per_second",
    "generation_tokens_per_second",
  ],
  "Tokens and cache": [
    "input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "cached_input_tokens",
    "cache_hits",
  ],
  Memory: [
    "client_rss_bytes",
    "sampled_peak_client_rss_bytes",
    "observed_processes_rss_bytes",
    "sampled_peak_observed_processes_rss_bytes",
    "system_available_bytes",
    "minimum_system_available_bytes",
    "system_swap_used_bytes",
    "gpu_memory_bytes",
    "provider_peak_memory_bytes",
  ],
};

export function InferenceMetrics({ metrics }: { metrics?: Metrics | null }) {
  return (
    <details className="inference-metrics">
      <summary>Inference Metrics</summary>
      <p className="inspection-note">
        Measurements describe their source. First token means the first
        observable token-bearing chunk, not a server-side token timestamp. RSS
        and system memory are not GPU allocator measurements.
      </p>
      {!metrics && (
        <p className="inspection-note">
          Inference profiling unavailable in this record.
        </p>
      )}
      {Object.entries(groups).map(([group, keys]) => (
        <section key={group}>
          <strong>{group}</strong>
          <dl className="invocation-metrics">
            {keys.map((key) => {
              const value = metrics?.values[key];
              return (
                <div key={key}>
                  <dt>{key.replaceAll("_", " ")}</dt>
                  <dd>
                    {value ? (
                      <>
                        {value.unit === "seconds"
                          ? `${(value.value * 1000).toFixed(1)} ms`
                          : value.unit === "bytes"
                            ? `${(value.value / (1024 * 1024)).toFixed(1)} MiB`
                            : `${value.value.toFixed(value.unit === "tokens/s" ? 1 : 0)} ${value.unit}`}
                        <small>{value.source.replaceAll("_", " ")}</small>
                      </>
                    ) : (
                      "Unavailable"
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>
        </section>
      ))}
      <p className="inspection-note">
        Requested thinking:{" "}
        {metrics?.requested_thinking ?? "unavailable / provider default"}.
        Thinking observation: {metrics?.thinking_observation ?? "unverified"}.
        Zero reported reasoning tokens is an observation, not proof of every
        internal engine setting. Hidden reasoning is never displayed.
      </p>
    </details>
  );
}

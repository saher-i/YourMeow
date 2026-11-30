import {
  Activity,
  ChevronRight,
  X,
  Maximize2,
  Minimize2,
  Copy,
} from "lucide-react";
import { useEffect, useState } from "react";
import { InferenceMetrics } from "./InferenceMetrics";
import type { Turn, RecordingMode } from "../types";
import {
  invocationGroups,
  type RecordedTrace,
  type InvocationGroup,
} from "./invocations";

function Json({ value }: { value: unknown }) {
  const [copied, setCopied] = useState(false);
  const text = JSON.stringify(value, null, 2);
  const tokens = text.split(
    /("(?:\\.|[^"\\])*"|\btrue\b|\bfalse\b|\bnull\b|\b-?\d+(?:\.\d+)?\b)/g,
  );
  return (
    <div className="inspection-json">
      <button
        aria-label="Copy permitted JSON"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(text);
            setCopied(true);
          } catch {
            setCopied(false);
          }
        }}
      >
        <Copy size={12} />
        {copied ? "Copied" : "Copy"}
      </button>
      <pre>
        <code>
          {tokens.map((token, i) => (
            <span className={i % 2 ? "json-value" : "json-punctuation"} key={i}>
              {token}
            </span>
          ))}
        </code>
      </pre>
    </div>
  );
}
const ms = (value?: number | null) =>
  value == null ? "Unavailable" : `${(value * 1000).toFixed(1)} ms`;
function InvocationCard({
  group,
  index,
  config,
  runStatus,
}: {
  group: InvocationGroup;
  index: number;
  config: unknown;
  runStatus: string;
}) {
  const { invocation: i, tools, transitions, outcome } = group;
  return (
    <div className="invocation-group">
      <details className="invocation-card">
        <summary>
          <span className="invocation-number">M{i.sequence}</span>
          <span>
            <strong>Model call #{i.sequence}</strong>
            <small>{outcome}</small>
            <small>{i.requested_model}</small>
          </span>
          <span className="invocation-status">
            {i.status}
            <small>{ms(i.duration_seconds)}</small>
          </span>
        </summary>
        <div className="invocation-body">
          <details>
            <summary>Input</summary>
            {i.messages == null ? (
              <p className="inspection-note">
                Input content unavailable under this recording policy. To debug
                a new attempt, select New chat recording → Full · saved locally,
                start a new chat, then reproduce once. This cannot recover data
                from this run.
              </p>
            ) : (
              i.messages.map((message, n) => (
                <section className="inspection-message" key={n}>
                  <label>
                    {n + 1} · {message.role.toUpperCase()}
                    {message.tool_call_id ? ` · ${message.tool_call_id}` : ""}
                  </label>
                  <p>{message.content}</p>
                  {message.tool_calls.length > 0 && (
                    <Json value={message.tool_calls} />
                  )}
                </section>
              ))
            )}
            <details>
              <summary>Model configuration</summary>
              <Json value={config} />
            </details>
            <details>
              <summary>Tool-choice provenance</summary>
              {i.request_provenance ? (
                <Json value={i.request_provenance} />
              ) : (
                <p className="inspection-note">
                  Unavailable in this record. Provider defaults are unknown.
                </p>
              )}
            </details>
            <p className="inspection-note">
              Prompt fingerprint: {i.prompt_fingerprint ?? "Unavailable"}
            </p>
          </details>
          {i.response_schema && (
            <details>
              <summary>Structured action schema</summary>
              <Json value={i.response_schema} />
            </details>
          )}
          <details>
            <summary>Tool definitions</summary>
            {i.tool_definitions == null ? (
              <p>Not retained.</p>
            ) : (
              <Json value={i.tool_definitions} />
            )}
          </details>
          <details>
            <summary>Output</summary>
            {i.response ? (
              <>
                {i.response.raw_content != null && (
                  <details>
                    <summary>Raw structured action</summary>
                    <Json value={i.response.raw_content} />
                  </details>
                )}
                {i.response.tool_calls.length > 0 && i.response.content && (
                  <small>
                    Intermediate output · requested tool · not a final response
                  </small>
                )}
                <p className="invocation-text">
                  {i.response.content || "No assistant text."}
                </p>
                {i.response.tool_calls.map((call) => (
                  <section key={call.id} className="inspection-message">
                    <strong>Requested {call.name}</strong>
                    <small>
                      Tool call ID: {call.id} · proposal, execution shown
                      separately
                    </small>
                    <Json value={call.arguments} />
                  </section>
                ))}
              </>
            ) : (
              <p className="inspection-note">
                No output retained for inspection. This does not establish that
                the provider returned an empty response. Full recording is
                required to inspect the raw structured action.
              </p>
            )}
            <p>
              Finish reason:{" "}
              {i.finish_reason ?? i.response?.finish_reason ?? "Unavailable"}
            </p>
            {i.error && <p className="form-error">{i.error}</p>}
            {i.response?.structured_error_details && (
              <details>
                <summary>Action validation details</summary>
                <Json value={i.response.structured_error_details} />
              </details>
            )}
            {(i.error === "invalid_structured_action" ||
              i.response?.structured_error === "invalid_structured_action") && (
              <p className="inspection-note">
                The provider response was rejected by the action validator. With
                Full recording, inspect Raw structured action, Structured action
                schema, finish reason and token usage. Empty output, malformed
                JSON, schema mismatch or an incomplete completion can cause
                rejection; this error alone does not identify which.
              </p>
            )}
          </details>
          <details>
            <summary>Decision</summary>
            <p>{outcome}</p>
            <p>Run status: {runStatus}</p>
            {transitions.length ? (
              transitions.map((t) => <p key={t}>{t}</p>)
            ) : (
              <p>Transition unavailable or not yet observed.</p>
            )}
            <p className="inspection-note">
              Observable control flow, not hidden model reasoning. Requested
              tools may be rejected or prevented by run limits.
            </p>
          </details>
          <InferenceMetrics metrics={i.inference_metrics} />
          <details>
            <summary>Metrics</summary>
            <dl className="invocation-metrics">
              {Object.entries({
                "Invocation ID": i.id.startsWith("live:")
                  ? "Unavailable (live display key only)"
                  : i.id,
                "Invocation number": i.sequence,
                Provider: i.provider,
                "Requested model": i.requested_model,
                "Reported model": i.actual_model ?? "Unavailable",
                "Input tokens": i.usage?.prompt_tokens ?? "Unavailable",
                "Output tokens": i.usage?.completion_tokens ?? "Unavailable",
                "Total tokens": i.usage?.total_tokens ?? "Unavailable",
                Duration: ms(i.duration_seconds),
                "Time to first token": ms(i.time_to_first_token_seconds),
                Status: i.status,
                "Finish reason": i.finish_reason ?? "Unavailable",
              }).map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </details>
        </div>
      </details>
      {tools.map((t, n) => (
        <details className="invocation-tool" key={t.id}>
          <summary>
            <span className="invocation-number">T{index + n + 1}</span>
            <span>
              <strong>
                Tool {t.requestedOnly ? "request" : "execution"} #
                {index + n + 1} · {t.tool_name}
              </strong>
              <small>
                {t.requestedOnly
                  ? "Requested · execution not observed"
                  : !t.started &&
                      t.status === "failed" &&
                      ["invalid_arguments", "unknown_tool"].includes(
                        t.error ?? "",
                      )
                    ? "Rejected before execution"
                    : `Tool ${t.status}`}
              </small>
            </span>
            <small>{ms(t.duration_seconds)}</small>
          </summary>
          <div className="invocation-body">
            <p>Requested by model call #{i.sequence}</p>
            <p>Tool call ID: {t.tool_call_id}</p>
            <p>
              Execution ID:{" "}
              {t.id.startsWith("live:") || t.requestedOnly
                ? "Unavailable"
                : t.id}
            </p>
            <p>
              {t.receiver
                ? `Result received by model call #${t.receiver}`
                : "Result receipt not established by retained model input."}
            </p>
            <details>
              <summary>Arguments</summary>
              {t.arguments == null ? (
                <p>Not retained.</p>
              ) : (
                <Json value={t.arguments} />
              )}
            </details>
            <details>
              <summary>Result</summary>
              {t.result == null ? (
                <p>No retained result.</p>
              ) : (
                <Json value={t.result} />
              )}
            </details>
            {t.error && <p className="form-error">{t.error}</p>}
            {["cancelled", "interrupted"].includes(t.status) && (
              <p className="inspection-note">
                Task cancellation does not prove a synchronous worker has
                stopped.
              </p>
            )}
          </div>
        </details>
      ))}
    </div>
  );
}

export function Trace({
  turn,
  onClose,
  recordingMode = "off",
}: {
  turn?: Turn;
  onClose: () => void;
  recordingMode?: RecordingMode;
}) {
  const [view, setView] = useState("invocations");
  const [expanded, setExpanded] = useState(false);
  const [recorded, setRecorded] = useState<RecordedTrace | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  useEffect(() => {
    setRecorded(null);
    setDetailError(null);
    if (!turn?.runId || recordingMode === "off") return;
    let stale = false;
    let timer: ReturnType<typeof setTimeout>;
    const abort = new AbortController();
    const load = async () => {
      try {
        const result = await fetch(
          `/api/runs/${encodeURIComponent(turn.runId!)}`,
          { signal: abort.signal },
        );
        if (!result.ok)
          throw Error(
            "Retained invocation details unavailable; showing permitted live events.",
          );
        const data: RecordedTrace = await result.json();
        if (!stale) {
          setRecorded(data);
          setDetailError(null);
        }
      } catch (error) {
        if (!stale && !abort.signal.aborted)
          setDetailError((error as Error).message);
      }
      if (!stale && ["running", "queued"].includes(turn.status))
        timer = setTimeout(load, 500);
    };
    void load();
    return () => {
      stale = true;
      abort.abort();
      clearTimeout(timer);
    };
  }, [turn?.runId, turn?.status, recordingMode]);
  const groups = turn
    ? invocationGroups(turn, recorded?.run.id === turn.runId ? recorded : null)
    : [];
  const reportedUsage =
    (turn?.usageModelCalls ?? 0) === (turn?.modelCalls ?? 0)
      ? turn?.usage
      : undefined;
  const planning =
    recorded?.run.id === turn?.runId && recorded?.run.planning
      ? recorded.run.planning
      : turn?.events.filter((e) => e.planning).at(-1)?.planning;
  const routerStatus =
    planning?.router?.status === "running" &&
    turn &&
    !["running", "queued"].includes(turn.status)
      ? turn.status
      : planning?.router?.status;
  const labels: Record<string, string> = {
    router_started: "Reasoning Router started",
    router_completed: "Reasoning Router completed",
    planning_disabled: "PlanCat disabled",
    planner_started: "PlanCat started",
    planner_completed: "PlanCat completed",
    run_started: "Run started",
    model_started: "Model started",
    model_completed: "Model completed",
    tool_requested: "Tool requested",
    tool_started: "Tool started",
    tool_completed: "Tool completed",
    tool_response: "Final reply supplied by tool; skipped model synthesis",
    tool_failed: "Tool failed",
    final_response: "Final response",
    run_completed: "Run completed",
    run_failed: "Run failed",
    run_cancelled: "Run cancelled",
  };
  return (
    <aside
      className={`trace-panel ${expanded ? "inspection-expanded" : ""}`}
      aria-label="Run details"
    >
      <header>
        <span>
          <Activity size={14} />
          Run details
        </span>
        <button
          className="icon-button"
          aria-label={expanded ? "Narrow run details" : "Expand run details"}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
        </button>
        <button
          className="icon-button"
          onClick={onClose}
          aria-label="Close trace"
        >
          <X size={16} />
        </button>
      </header>
      {turn ? (
        <>
          <div className="trace-overview">
            <span className={`status-label ${turn.status}`}>
              {turn.status === "running"
                ? "Running"
                : turn.status.replace(/^./, (c) => c.toUpperCase())}
            </span>
            <h3>
              {turn.historical
                ? "Recorded historical run"
                : "Behind the conversation"}
            </h3>
            <dl>
              <dt>Agent</dt>
              <dd>
                {turn.events.find((e) => e.agent)?.agent ?? "Unavailable"}
              </dd>
              <dt>Provider</dt>
              <dd>{turn.model.provider}</dd>
              <dt>Model</dt>
              <dd title={turn.model.name}>{turn.model.name}</dd>
              <dt>Model calls</dt>
              <dd>{turn.modelCalls}</dd>
              <dt>Tool calls</dt>
              <dd>{turn.toolCalls}</dd>
              <dt>Elapsed</dt>
              <dd>
                {turn.elapsed !== undefined
                  ? `${turn.elapsed.toFixed(2)} s`
                  : "Unavailable"}
              </dd>
              <dt>Prompt tokens</dt>
              <dd>{reportedUsage?.prompt_tokens ?? "Unavailable"}</dd>
              <dt>Output tokens</dt>
              <dd>{reportedUsage?.completion_tokens ?? "Unavailable"}</dd>
              <dt>Total tokens</dt>
              <dd>{reportedUsage?.total_tokens ?? "Unavailable"}</dd>
            </dl>
            <label className="eyebrow">RUN ID</label>
            <p className="run-id">{turn.runId || "Waiting for runtime"}</p>
            {turn.error && <p className="form-error">{turn.error}</p>}
          </div>
          {planning?.router && (
            <details className="invocation-card router-card">
              <summary>
                <span className="invocation-number">R</span>
                <span>
                  <strong>Reasoning Router · {routerStatus}</strong>
                  <small>{planning.router.model}</small>
                </span>
                <small>{ms(planning.router.duration_seconds)}</small>
              </summary>
              <div className="invocation-body">
                <p>Binary reasoning-benefit routing · no tools or plan.</p>
                <dl className="invocation-metrics">
                  <div>
                    <dt>Requires thinking</dt>
                    <dd>
                      {planning.router.decision
                        ? planning.router.decision.requires_thinking
                          ? "Yes"
                          : "No"
                        : "Unavailable"}
                    </dd>
                  </div>
                  <div>
                    <dt>Router output format</dt>
                    <dd>
                      {planning.router.implementation === "classifier"
                        ? "Historical classifier"
                        : (planning.router.route_format ?? "boolean")}
                    </dd>
                  </div>
                  {planning.router.selected_route && (
                    <div>
                      <dt>Selected route</dt>
                      <dd>{planning.router.selected_route}</dd>
                    </div>
                  )}
                  <div>
                    <dt>PlanCat invoked</dt>
                    <dd>
                      {planning.planner_invoked == null
                        ? "Unavailable"
                        : planning.planner_invoked
                          ? "Yes"
                          : "No"}
                    </dd>
                  </div>
                  <div>
                    <dt>Router latency</dt>
                    <dd>{ms(planning.router.duration_seconds)}</dd>
                  </div>
                  <div>
                    <dt>Input tokens</dt>
                    <dd>
                      {planning.router.input_token_count ??
                        planning.router.usage?.prompt_tokens ??
                        "Unavailable"}
                    </dd>
                  </div>
                  <div>
                    <dt>Output tokens</dt>
                    <dd>
                      {planning.router.usage?.completion_tokens ??
                        "Unavailable"}
                    </dd>
                  </div>
                </dl>
                {!!planning.router.attempts?.length && (
                  <details>
                    <summary>Router attempts</summary>
                    {planning.router.attempts.map((attempt, index) => (
                      <p key={index}>
                        {index + 1}. {attempt.provider} · {attempt.model} ·{" "}
                        {attempt.status} · {ms(attempt.duration_seconds)}
                        {attempt.fallback_reason &&
                          ` · ${attempt.fallback_reason}`}
                      </p>
                    ))}
                  </details>
                )}
                {planning.router.skip_reason && (
                  <p>Skipped: explicit executor thinking override.</p>
                )}
                <p>
                  Applied executor thinking:{" "}
                  {planning.applied_thinking ?? "Unavailable"}
                </p>
                {planning.router.fallback_reason && (
                  <p role="status">
                    Router fallback to thinking ON:{" "}
                    {planning.router.fallback_reason}
                  </p>
                )}
              </div>
            </details>
          )}
          {planning && (
            <details className="invocation-card planner-card">
              <summary>
                <span className="invocation-number">P</span>
                <span>
                  <strong>PlanCat · {planning.status}</strong>
                  <small>{planning.model}</small>
                </span>
                <small>
                  {planning.planner_invoked === false
                    ? "Not invoked"
                    : ms(planning.duration_seconds)}
                </small>
              </summary>
              <div className="invocation-body">
                <p>
                  Upfront advisory plan · not hidden reasoning or completed
                  work.
                </p>
                <dl className="invocation-metrics">
                  <div>
                    <dt>Reasoning policy</dt>
                    <dd>{planning.reasoning_mode}</dd>
                  </div>
                  <div>
                    <dt>Recommended thinking</dt>
                    <dd>{planning.decision?.thinking ?? "Unavailable"}</dd>
                  </div>
                  <div>
                    <dt>Applied executor thinking</dt>
                    <dd>
                      {planning.applied_thinking ??
                        "Provider default / unavailable"}
                    </dd>
                  </div>
                  <div>
                    <dt>Planner latency</dt>
                    <dd>
                      {planning.planner_invoked === false
                        ? "Not invoked"
                        : ms(planning.duration_seconds)}
                    </dd>
                  </div>
                  <div>
                    <dt>Planner tokens</dt>
                    <dd>
                      {planning.planner_invoked === false
                        ? "Not invoked"
                        : (planning.usage?.total_tokens ?? "Unavailable")}
                    </dd>
                  </div>
                </dl>
                {planning.output_text && (
                  <details>
                    <summary>Recorded planner output</summary>
                    <pre className="invocation-text">
                      {planning.output_text}
                    </pre>
                  </details>
                )}
                {planning.fallback_reason && (
                  <p role="status">
                    Fallback: {planning.fallback_reason}. Adaptive requests ON;
                    explicit ON/OFF overrides win.
                  </p>
                )}
                {planning.decision ? (
                  <>
                    <p>Complexity: {planning.decision.complexity}</p>
                    <p>{planning.decision.justification}</p>
                    <details>
                      <summary>Execution checklist · advisory</summary>
                      <ol>
                        {planning.decision.checklist.map((item, n) => (
                          <li key={n}>{item}</li>
                        ))}
                      </ol>
                    </details>
                    <details>
                      <summary>Constraints</summary>
                      <ul>
                        {planning.decision.constraints.map((item, n) => (
                          <li key={n}>{item}</li>
                        ))}
                      </ul>
                    </details>
                    <details>
                      <summary>Missing information</summary>
                      <ul>
                        {planning.decision.missing_information.map(
                          (item, n) => (
                            <li key={n}>{item}</li>
                          ),
                        )}
                      </ul>
                    </details>
                  </>
                ) : (
                  <p className="inspection-note">
                    {planning.planner_invoked === false
                      ? "Planning was skipped or disabled; no planner output was generated."
                      : "No retained plan content under this recording mode, or no validated plan was produced."}
                  </p>
                )}
              </div>
            </details>
          )}
          {turn.cache && (
            <details className="inspection-section">
              <summary>CacheCat · {turn.cache.status}</summary>
              <p>
                Lookup: {ms(turn.cache.duration_seconds)}. Source:{" "}
                {turn.cache.source ?? "none"}.
              </p>
              <p>
                Review provenance: {turn.cache.reviewed_by ?? "unavailable"}.
              </p>
              <p>
                Embedding: {ms(turn.cache.embedding_seconds)}. Index:{" "}
                {ms(turn.cache.index_seconds)}.
              </p>
              {turn.cache.similarity != null && (
                <p>Similarity: {turn.cache.similarity} (not correctness).</p>
              )}
              {turn.cache.error && <p>{turn.cache.error}</p>}
              <p>
                Semantic shadow matches do not replace this response. Cache hits
                create no model invocation or token usage.
              </p>
            </details>
          )}
          {turn.acknowledgement && (
            <details className="inspection-section">
              <summary>Delivered acknowledgment</summary>
              <p>{turn.acknowledgement}</p>
              {turn.events.find((e) => e.type === "acknowledgement")
                ?.acknowledgement_details && (
                <Json
                  value={
                    turn.events.find((e) => e.type === "acknowledgement")
                      ?.acknowledgement_details
                  }
                />
              )}
              <p>Separate from final response and model token latency.</p>
            </details>
          )}
          <div className="trace-views">
            <button
              aria-pressed={view === "invocations"}
              onClick={() => setView("invocations")}
            >
              Invocations
            </button>
            <button
              aria-pressed={view === "events"}
              onClick={() => setView("events")}
            >
              Raw events
            </button>
          </div>
          {recorded?.completeness.redacted && (
            <p className="inspection-note">
              Redacted or incomplete content. Removed information is not
              reconstructed.
            </p>
          )}
          {detailError && (
            <p className="inspection-note" role="status">
              {detailError}
            </p>
          )}
          {view === "invocations" ? (
            <div className="trace-invocations">
              {groups.length ? (
                groups.map((g, n) => (
                  <InvocationCard
                    key={g.invocation.id}
                    group={g}
                    index={groups
                      .slice(0, n)
                      .reduce((sum, x) => sum + x.tools.length, 0)}
                    config={recorded?.run.model_config_snapshot ?? turn.model}
                    runStatus={recorded?.run.status ?? turn.status}
                  />
                ))
              ) : (
                <p className="inspection-note">
                  {turn.cache?.status === "hit"
                    ? "Reviewed cache reply; no model was invoked."
                    : "Waiting for a model invocation."}
                </p>
              )}
            </div>
          ) : (
            <div className="trace-timeline">
              <div className="eyebrow">
                EXECUTION FLOW <span>{turn.events.length} events</span>
              </div>
              {turn.events.map((e, i) => (
                <div className="trace-event" key={i}>
                  <span
                    className={`timeline-dot ${e.type.includes("failed") ? "error" : ""}`}
                  />
                  <div>
                    <strong>{labels[e.type] || e.type}</strong>
                    <small>
                      {e.tool_name || e.node || "Runtime"}
                      {e.duration_seconds != null
                        ? ` · ${(e.duration_seconds * 1000).toFixed(1)} ms`
                        : ""}
                    </small>
                  </div>
                  <ChevronRight size={12} />
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <div className="trace-empty">
          <Activity size={22} />
          <h3>A little transparency.</h3>
          <p>
            Send a message to see model calls, tools, and timing as they happen.
          </p>
        </div>
      )}
      <div className="trace-footer">
        <span className="tiny-dot" />
        {recordingMode === "off"
          ? "Temporary · permitted live events only"
          : `${recordingMode} recording · retained details`}
      </div>
    </aside>
  );
}

import { Activity, ChevronRight, X } from "lucide-react";
import type { Turn } from "../types";
export function Trace({ turn, onClose }: { turn?: Turn; onClose: () => void }) {
  const reportedUsage =
    (turn?.usageModelCalls ?? 0) === (turn?.modelCalls ?? 0)
      ? turn?.usage
      : undefined;
  const labels: Record<string, string> = {
    run_started: "Run started",
    model_started: "Model started",
    model_completed: "Model completed",
    tool_requested: "Tool requested",
    tool_started: "Tool started",
    tool_completed: "Tool completed",
    tool_failed: "Tool failed",
    final_response: "Final response",
    run_completed: "Run completed",
    run_failed: "Run failed",
    run_cancelled: "Run cancelled",
  };
  return (
    <aside className="trace-panel" aria-label="Run details">
      <header>
        <span>
          <Activity size={14} />
          Run details
        </span>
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
        Live runtime events · nothing recorded
      </div>
    </aside>
  );
}

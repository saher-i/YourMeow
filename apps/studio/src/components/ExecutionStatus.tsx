import { useEffect, useState } from "react";
import type { Turn } from "../types";

export function executionStep(turn: Turn): string {
  const e = turn.events
    .filter((event) => !event.type.startsWith("acknowledgement"))
    .at(-1);
  if (!e) return "Waiting to start…";
  if (e.type === "model_retry")
    return e.error === "model_timeout"
      ? "Retrying timed-out model call · same settings…"
      : "Retrying empty budget-exhausted response · same settings…";
  const call = Math.max(1, e.model_calls);
  if (e.type === "cache_lookup")
    return "Cache lookup finished · continuing execution…";
  if (e.type === "router_started") return "Routing reasoning mode…";
  if (e.type === "planner_started") return "Planning…";
  if (e.type === "tool_started")
    return `Running tool · ${e.tool_name ?? e.tool_call?.name ?? "tool"}`;
  if (e.type === "tool_requested")
    return `Requested tool · ${e.tool_name ?? e.tool_call?.name ?? "tool"}`;
  if (e.type === "tool_completed")
    return "Tool finished · continuing execution…";
  if (e.type === "model_event" && e.model_event?.type === "text_delta")
    return `Model call #${call} · Streaming provisional text…`;
  if (e.type === "model_started" || e.type === "model_event")
    return `Model call #${call} · Waiting for response…`;
  if (e.type === "model_completed")
    return `Model call #${call} · Processing completed output…`;
  if (e.type.startsWith("router_"))
    return "Routing finished · continuing execution…";
  if (e.type.startsWith("planner_"))
    return "Planning finished · continuing execution…";
  return "Preparing execution…";
}

export function ExecutionStatus({ turn }: { turn: Turn }) {
  const [started] = useState(() => performance.now());
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(
      () => setSeconds((performance.now() - started) / 1000),
      250,
    );
    return () => window.clearInterval(timer);
  }, [started]);
  return (
    <div className="working" role="status">
      <span className="working-dots">
        <i />
        <i />
        <i />
      </span>
      {executionStep(turn)}{" "}
      <small>{seconds.toFixed(1)}s · since display started</small>
    </div>
  );
}

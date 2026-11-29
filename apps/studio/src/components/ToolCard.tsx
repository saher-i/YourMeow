import {
  Check,
  ChevronRight,
  LoaderCircle,
  Wrench,
  AlertCircle,
  Minus,
} from "lucide-react";
import type { ToolCardState } from "../types";
export function ToolCard({ tool }: { tool: ToolCardState }) {
  const Icon =
    tool.status === "Completed"
      ? Check
      : tool.status === "Running"
        ? LoaderCircle
        : tool.status === "Failed"
          ? AlertCircle
          : tool.status === "Interrupted"
            ? Minus
            : Wrench;
  return (
    <details className="tool-card" data-status={tool.status}>
      <summary>
        <ChevronRight className="disclosure" size={13} />
        <Wrench size={14} />
        <span className="tool-name">{tool.name}</span>
        <span className="tool-state">
          <Icon size={12} className={tool.status === "Running" ? "spin" : ""} />
          {tool.status}
        </span>
      </summary>
      <div className="tool-details">
        <h4>Arguments</h4>
        <pre>
          {tool.arguments
            ? JSON.stringify(tool.arguments, null, 2)
            : "Unavailable"}
        </pre>
        <h4>{tool.error ? "Error" : "Result"}</h4>
        <pre>
          {tool.error ||
            (tool.result !== undefined
              ? JSON.stringify(tool.result, null, 2)
              : tool.status === "Interrupted"
                ? "No completed result was received."
                : "Awaiting tool result")}
        </pre>
        {tool.retryable === false && (
          <p>Non-retryable for this user request.</p>
        )}
        {tool.errorDetails != null && (
          <pre>{JSON.stringify(tool.errorDetails, null, 2)}</pre>
        )}
        {tool.duration !== undefined && (
          <p>
            Duration <span>{(tool.duration * 1000).toFixed(1)} ms</span>
          </p>
        )}
      </div>
    </details>
  );
}

import type {
  Turn,
  ToolCall,
  ToolResult,
  Usage,
  ModelSettings,
  InferenceMetrics,
} from "../types";

export interface InputMessage {
  role: string;
  content: string;
  tool_calls: ToolCall[];
  tool_call_id: string | null;
}
export interface Invocation {
  id: string;
  sequence: number;
  provider: string;
  requested_model: string;
  actual_model?: string | null;
  status: string;
  messages?: InputMessage[] | null;
  tool_definitions?: unknown[] | null;
  response?: {
    raw_content?: string | null;
    structured_error?: string | null;
    structured_error_details?: Record<string, unknown> | null;
    content: string;
    tool_calls: ToolCall[];
    finish_reason: string;
  } | null;
  finish_reason?: string | null;
  usage?: Usage | null;
  duration_seconds?: number | null;
  time_to_first_token_seconds?: number | null;
  prompt_fingerprint?: string | null;
  response_schema?: Record<string, unknown> | null;
  request_provenance?: Record<string, unknown> | null;
  inference_metrics?: InferenceMetrics | null;
  error?: string | null;
}
export interface Execution {
  id: string;
  invocation_id: string;
  tool_call_id: string;
  tool_name: string;
  status: string;
  arguments?: Record<string, unknown> | null;
  result?:
    | (Omit<ToolResult, "duration_seconds"> & {
        duration_seconds?: number | null;
      })
    | null;
  error?: string | null;
  duration_seconds?: number | null;
}
export interface RecordedTrace {
  recording_mode: string;
  completeness: { redacted: boolean; recording_status: string };
  run: {
    id: string;
    status: string;
    model_config_snapshot: ModelSettings;
    planning?: import("../types").PlanningTrace | null;
  };
  model_invocations: Invocation[];
  tool_executions: Execution[];
  runtime_events: {
    type: string;
    sequence: number;
    invocation_id: string | null;
    tool_execution_id: string | null;
    payload: { node?: string | null };
  }[];
}
export interface InvocationGroup {
  invocation: Invocation;
  tools: (Execution & {
    started: boolean;
    receiver?: number;
    requestedOnly?: boolean;
  })[];
  transitions: string[];
  outcome: string;
}

export function invocationGroups(
  turn: Turn,
  recorded?: RecordedTrace | null,
): InvocationGroup[] {
  const terminal = !["running", "queued"].includes(turn.status);
  const invocations: Invocation[] = recorded
    ? [...recorded.model_invocations]
    : turn.events
        .filter((e) => e.type === "model_started")
        .map((e) => {
          const done = turn.events.find(
            (d) =>
              d.model_calls === e.model_calls &&
              ["model_completed", "model_failed"].includes(d.type),
          );
          const failed = turn.events.find(
            (d) =>
              d.model_calls === e.model_calls &&
              ["run_failed", "run_cancelled"].includes(d.type),
          );
          const calls = Object.entries(turn.tools)
            .filter(([k]) => k.startsWith(`${e.model_calls}:`))
            .map(([, t]) => ({
              id: t.id,
              name: t.name,
              arguments: t.arguments ?? {},
            }));
          return {
            id: `live:${e.run_id}:${e.model_calls}`,
            sequence: e.model_calls,
            provider: turn.model.provider,
            requested_model: turn.model.name,
            status:
              failed?.error === "invalid_structured_action"
                ? "failed"
                : done
                  ? done.error
                    ? "failed"
                    : "completed"
                  : failed?.type === "run_cancelled"
                    ? "cancelled"
                    : terminal
                      ? turn.status
                      : "running",
            duration_seconds: done?.duration_seconds,
            usage: done?.usage,
            inference_metrics: done?.inference_metrics,
            response: calls.length
              ? { content: "", tool_calls: calls, finish_reason: "unavailable" }
              : null,
            error: done?.error ?? failed?.error,
          };
        });
  return invocations
    .sort((a, b) => a.sequence - b.sequence)
    .map((invocation) => {
      const events =
        recorded?.runtime_events.filter(
          (e) => e.invocation_id === invocation.id,
        ) ?? [];
      const tools: InvocationGroup["tools"] = recorded
        ? recorded.tool_executions
            .filter((t) => t.invocation_id === invocation.id)
            .map((t) => {
              // A receiver is only established by retained input after the requesting invocation.
              const receiver =
                ["completed", "failed"].includes(t.status) && t.result
                  ? invocations
                      .filter((i) => i.sequence > invocation.sequence)
                      .sort((a, b) => a.sequence - b.sequence)
                      .find((i) => {
                        const messages = i.messages ?? [];
                        const lastRequest = messages.reduce(
                          (last, m, index) =>
                            m.role === "assistant" &&
                            m.tool_calls.some((c) => c.id === t.tool_call_id)
                              ? index
                              : last,
                          -1,
                        );
                        return (
                          lastRequest >= 0 &&
                          messages
                            .slice(lastRequest + 1)
                            .some(
                              (m) =>
                                m.role === "tool" &&
                                m.tool_call_id === t.tool_call_id,
                            )
                        );
                      })?.sequence
                  : undefined;
              return {
                ...t,
                started: events.some(
                  (e) =>
                    e.type === "tool_started" && e.tool_execution_id === t.id,
                ),
                receiver,
              };
            })
        : Object.entries(turn.tools)
            .filter(([k]) => k.startsWith(`${invocation.sequence}:`))
            .map(([key, t]) => ({
              id: `live:${key}`,
              invocation_id: invocation.id,
              tool_call_id: t.id,
              tool_name: t.name,
              status: t.status.toLowerCase(),
              arguments: t.arguments,
              duration_seconds: t.duration,
              error: t.error,
              result:
                t.result === undefined
                  ? null
                  : {
                      tool_call_id: t.id,
                      tool_name: t.name,
                      success: t.status === "Completed",
                      output: t.result,
                      error: t.error ?? null,
                      duration_seconds: t.duration ?? null,
                    },
              started: turn.events.some(
                (e) =>
                  e.type === "tool_started" &&
                  e.model_calls === invocation.sequence &&
                  e.tool_call_id === t.id,
              ),
            }));
      for (const call of invocation.response?.tool_calls ?? []) {
        if (!tools.some((t) => t.tool_call_id === call.id))
          tools.push({
            id: `proposed:${invocation.id}:${call.id}`,
            invocation_id: invocation.id,
            tool_call_id: call.id,
            tool_name: call.name,
            arguments: call.arguments,
            status: "requested",
            started: false,
            requestedOnly: true,
          });
      }
      const transitions: string[] = [];
      const observedTools = recorded
        ? events.some((e) => e.payload.node === "tools")
        : turn.events.some(
            (e) => e.model_calls === invocation.sequence && e.node === "tools",
          );
      if (observedTools)
        transitions.push("model → tools (observed node entry)");
      const next = invocations.find(
        (i) => i.sequence === invocation.sequence + 1,
      );
      if (observedTools && next)
        transitions.push("tools → model (observed next model call)");
      const final = recorded
        ? events.some((e) => e.type === "final_response")
        : turn.events.some(
            (e) =>
              e.model_calls === invocation.sequence &&
              e.type === "final_response",
          );
      if (final)
        transitions.push("run → END (successful finalization observed)");
      const count = invocation.response?.tool_calls.length ?? tools.length;
      const completionError =
        invocation.response?.structured_error ?? invocation.error;
      if (completionError === "invalid_structured_action")
        invocation = { ...invocation, status: "failed" };
      const outcome =
        completionError === "invalid_structured_action"
          ? "Structured action rejected · no tool executed by this invocation"
          : invocation.status !== "completed"
            ? invocation.status
            : count
              ? count === 1
                ? `Requested ${tools[0]?.tool_name ?? "one tool"}`
                : `Requested ${count} tools`
              : final
                ? "Generated final response"
                : "Completed model turn";
      return { invocation, tools, transitions, outcome };
    });
}

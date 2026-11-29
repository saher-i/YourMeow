import { describe, expect, it } from "vitest";
import { invocationGroups, type RecordedTrace } from "./invocations";
import type { Turn } from "../types";
const model = {
  provider: "lmstudio",
  name: "test",
  base_url: null,
  temperature: 0,
  max_tokens: 4096,
};
const turn: Turn = {
  id: "t",
  user: "hi",
  status: "failed",
  error: "invalid_structured_action",
  model,
  modelCalls: 1,
  toolCalls: 0,
  tools: {},
  events: [
    { type: "model_started", run_id: "r", model_calls: 1 },
    { type: "model_completed", run_id: "r", model_calls: 1 },
    {
      type: "run_failed",
      run_id: "r",
      model_calls: 1,
      error: "invalid_structured_action",
    },
  ] as Turn["events"],
};
describe("rejected structured invocation", () => {
  it("does not report a live rejected action as a completed model turn", () => {
    const [group] = invocationGroups(turn);
    expect(group.invocation.status).toBe("failed");
    expect(group.outcome).toContain("Structured action rejected");
  });
  it("recognizes historical rejection even if the provider invocation completed", () => {
    const trace: RecordedTrace = {
      recording_mode: "full",
      completeness: { redacted: false, recording_status: "complete" },
      run: { id: "r", status: "failed", model_config_snapshot: model },
      model_invocations: [
        {
          id: "i",
          sequence: 1,
          provider: "lmstudio",
          requested_model: "test",
          status: "completed",
          response: {
            content: "",
            tool_calls: [],
            finish_reason: "stop",
            structured_error: "invalid_structured_action",
          },
        },
      ],
      tool_executions: [],
      runtime_events: [],
    };
    const [group] = invocationGroups(turn, trace);
    expect(group.invocation.status).toBe("failed");
    expect(trace.model_invocations[0].status).toBe("completed");
    expect(group.outcome).toContain("Structured action rejected");
  });
});

it("marks a timed-out attempt failed even when the later retry succeeds", () => {
  const live = {
    ...turn,
    status: "completed" as const,
    error: undefined,
    events: [
      { type: "model_started", run_id: "r", model_calls: 1 },
      {
        type: "model_failed",
        run_id: "r",
        model_calls: 1,
        error: "model_timeout",
        duration_seconds: 90,
      },
      { type: "model_started", run_id: "r", model_calls: 2 },
      { type: "model_completed", run_id: "r", model_calls: 2 },
    ] as Turn["events"],
  };
  const groups = invocationGroups(live);
  expect(groups[0].invocation.status).toBe("failed");
  expect(groups[0].invocation.error).toBe("model_timeout");
  expect(groups[1].invocation.status).toBe("completed");
});

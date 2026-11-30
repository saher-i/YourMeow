import { describe, expect, it } from "vitest";
import { executionStep } from "./ExecutionStatus";
import type { Turn, RuntimeEvent } from "../types";

describe("execution step", () => {
  const step = (event: Partial<RuntimeEvent>) =>
    executionStep({ events: [{ model_calls: 2, ...event }] } as Turn);
  it("uses observed router, planner, model and tool events", () => {
    expect(step({ type: "model_retry", error: "model_timeout" })).toContain(
      "timed-out",
    );
    expect(step({ type: "router_started" })).toBe("Routing reasoning mode…");
    expect(step({ type: "planner_started" })).toBe("Planning…");
    expect(step({ type: "model_started" })).toContain("Model call #2");
    expect(step({ type: "tool_started", tool_name: "example" })).toBe(
      "Running tool · example",
    );
    expect(
      step({
        type: "model_event",
        model_event: { type: "text_delta", delta: "Hi" },
      }),
    ).toContain("provisional");
    expect(step({ type: "tool_completed" })).toContain("Tool finished");
    expect(executionStep({ events: [] } as unknown as Turn)).toBe(
      "Waiting to start…",
    );
  });
});

it("does not replace the execution stage with acknowledgment preparation", () => {
  expect(
    executionStep({
      events: [
        { type: "model_started", model_calls: 1 },
        { type: "acknowledgement_prepared", model_calls: 1 },
      ],
    } as Turn),
  ).toContain("Model call #1");
});

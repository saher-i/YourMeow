import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { InferenceMetrics } from "./InferenceMetrics";

describe("inference measurements", () => {
  it("renders older records without inventing measurements", () => {
    render(<InferenceMetrics />);
    expect(
      screen.getByText("Inference profiling unavailable in this record."),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Unavailable").length).toBeGreaterThan(10);
  });
  it("preserves zero and labels provider evidence separately from client timing", () => {
    render(
      <InferenceMetrics
        metrics={{
          schema_version: "1.0",
          thinking_observation: "reasoning_tokens_zero",
          values: {
            reasoning_tokens: {
              value: 0,
              unit: "tokens",
              source: "provider_reported",
            },
            first_visible_text_seconds: {
              value: 0.125,
              unit: "seconds",
              source: "client_measured",
            },
          },
        }}
      />,
    );
    expect(screen.getByText("0 tokens")).toBeInTheDocument();
    expect(screen.getByText("125.0 ms")).toBeInTheDocument();
    expect(screen.getByText("provider reported")).toBeInTheDocument();
    expect(screen.getByText("client measured")).toBeInTheDocument();
  });
});

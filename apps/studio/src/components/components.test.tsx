import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { ToolCard } from "./ToolCard";
import { Settings } from "./Settings";
import { Trace } from "./Trace";
const model = {
  provider: "mock",
  name: "echo",
  base_url: null,
  temperature: null,
  max_tokens: null,
};
const agent = {
  id: "cat",
  name: "Cat",
  description: "Test",
  examples: [],
  model,
};
describe("tool and trace UI", () => {
  it("collapses actual arguments/results by default and shows lifecycle", () => {
    const tool = {
      id: "one",
      name: "add",
      status: "Completed" as const,
      arguments: { a: 2 },
      result: { sum: 5 },
      duration: 0.1,
    };
    const { container } = render(<ToolCard tool={tool} />);
    const details = container.querySelector("details")!;
    expect(details.open).toBe(false);
    expect(screen.getByText("Completed")).toBeInTheDocument();
    fireEvent.click(container.querySelector("summary")!);
    expect(details.open).toBe(true);
    expect(screen.getByText(/"sum": 5/)).toBeInTheDocument();
    expect(screen.getByText("100.0 ms")).toBeInTheDocument();
  });
  it("shows unknown metrics as unavailable", () => {
    render(
      <Trace
        onClose={() => {}}
        turn={{
          id: "r",
          user: "hi",
          status: "failed",
          error: "ProviderUnavailableError",
          events: [],
          tools: {},
          model,
          modelCalls: 1,
          toolCalls: 0,
        }}
      />,
    );
    expect(screen.getByText("ProviderUnavailableError")).toBeInTheDocument();
    for (const label of [
      "Agent",
      "Elapsed",
      "Prompt tokens",
      "Output tokens",
      "Total tokens",
    ]) {
      expect(screen.getByText(label).nextElementSibling).toHaveTextContent(
        "Unavailable",
      );
    }
  });
});
describe("settings UI", () => {
  it("validates and applies next-run preferences without credentials", () => {
    const apply = vi.fn();
    render(
      <Settings
        agent={agent}
        model={model}
        allowCloud={false}
        onApply={apply}
        onClose={() => {}}
      />,
    );
    fireEvent.change(screen.getByLabelText("Model identifier"), {
      target: { value: "" },
    });
    fireEvent.submit(
      screen
        .getByRole("button", { name: "Apply preferences" })
        .closest("form")!,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("required");
    expect(apply).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Model identifier"), {
      target: { value: "changed" },
    });
    fireEvent.submit(
      screen
        .getByRole("button", { name: "Apply preferences" })
        .closest("form")!,
    );
    expect(apply).toHaveBeenCalledWith({ ...model, name: "changed" }, false);
    expect(screen.queryByText(/API key/i)).not.toBeInTheDocument();
  });
});

it("does not fabricate zero-duration metrics from null runtime fields", () => {
  render(
    <Trace
      onClose={() => {}}
      turn={{
        id: "r",
        user: "hi",
        status: "completed",
        events: [
          {
            type: "model_started",
            run_id: "run",
            agent: "Cat",
            node: "model",
            model_calls: 1,
            tool_calls: 0,
            duration_seconds: null,
          },
        ],
        tools: {},
        model,
        modelCalls: 1,
        toolCalls: 0,
      }}
    />,
  );
  expect(screen.queryByText(/0.0 ms/)).not.toBeInTheDocument();
});

it("does not show a prior model turn’s token count as a cancelled run total", () => {
  render(
    <Trace
      onClose={() => {}}
      turn={{
        id: "r",
        user: "hi",
        status: "cancelled",
        events: [],
        tools: {},
        model,
        modelCalls: 2,
        toolCalls: 0,
        usageModelCalls: 1,
        usage: { prompt_tokens: 3, completion_tokens: 2, total_tokens: 5 },
      }}
    />,
  );
  expect(screen.getByText("Total tokens").nextElementSibling).toHaveTextContent(
    "Unavailable",
  );
});

it("shows structured validation details and request-scoped non-retryability", () => {
  render(
    <ToolCard
      tool={{
        id: "bad",
        name: "example",
        status: "Failed",
        error: "invalid_arguments",
        retryable: false,
        errorDetails: { issues: [{ path: ["amount"], rule: "type" }] },
      }}
    />,
  );
  expect(
    screen.getByText("Non-retryable for this user request."),
  ).toBeInTheDocument();
  expect(screen.getByText(/"amount"/)).toBeInTheDocument();
});

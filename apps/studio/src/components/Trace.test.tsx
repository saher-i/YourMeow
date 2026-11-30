import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, it, expect, vi } from "vitest";
import { Trace } from "./Trace";
import { invocationGroups, type RecordedTrace } from "./invocations";
import type { Turn } from "../types";

const model = {
  provider: "mock",
  name: "script",
  base_url: null,
  temperature: 0,
  max_tokens: 512,
};
const turn: Turn = {
  id: "turn",
  user: "question",
  runId: "run",
  status: "completed",
  historical: true,
  model,
  modelCalls: 3,
  toolCalls: 3,
  events: [],
  tools: {},
};
const request = { id: "reused", name: "add", arguments: { a: 2, b: 3 } };
function fixture(): RecordedTrace {
  const invocations = [1, 2, 3].map((n) => ({
    id: `inv-${n}`,
    sequence: n,
    provider: "mock",
    requested_model: "script",
    status: "completed",
    messages: [
      {
        role: "system",
        content: "Actual system",
        tool_calls: [],
        tool_call_id: null,
      },
      {
        role: "user",
        content: "Actual user",
        tool_calls: [],
        tool_call_id: null,
      },
      ...(n > 1
        ? [
            {
              role: "assistant",
              content: "mixed",
              tool_calls: [request],
              tool_call_id: null,
            },
            {
              role: "tool",
              content: '{"sum":5}',
              tool_calls: [],
              tool_call_id: "reused",
            },
          ]
        : []),
    ],
    tool_definitions: [],
    response: {
      content: n === 3 ? "Actual final" : "mixed",
      tool_calls:
        n === 3
          ? []
          : n === 1
            ? [request, { ...request, id: "other" }]
            : [request],
      finish_reason: "stop",
    },
    usage: null,
    duration_seconds: n / 10,
    finish_reason: "stop",
  }));
  return {
    recording_mode: "full",
    completeness: { redacted: false, recording_status: "complete" },
    run: { id: "run", status: "completed", model_config_snapshot: model },
    model_invocations: invocations,
    tool_executions: [
      {
        id: "exec1",
        invocation_id: "inv-1",
        tool_call_id: "reused",
        tool_name: "add",
        status: "completed",
        result: {
          tool_call_id: "reused",
          tool_name: "add",
          success: true,
          output: { sum: 5 },
          error: null,
          duration_seconds: 0.001,
        },
      },
      {
        id: "exec2",
        invocation_id: "inv-1",
        tool_call_id: "other",
        tool_name: "add",
        status: "failed",
        error: "invalid_arguments",
      },
      {
        id: "exec3",
        invocation_id: "inv-2",
        tool_call_id: "reused",
        tool_name: "add",
        status: "completed",
        result: {
          tool_call_id: "reused",
          tool_name: "add",
          success: true,
          output: { sum: 5 },
          error: null,
          duration_seconds: 0.001,
        },
      },
    ],
    runtime_events: [
      {
        type: "tool_started",
        sequence: 1,
        invocation_id: "inv-1",
        tool_execution_id: "exec1",
        payload: { node: "tools" },
      },
      {
        type: "tool_started",
        sequence: 2,
        invocation_id: "inv-2",
        tool_execution_id: "exec3",
        payload: { node: "tools" },
      },
      {
        type: "final_response",
        sequence: 3,
        invocation_id: "inv-3",
        tool_execution_id: null,
        payload: {},
      },
    ],
  };
}
afterEach(() => vi.unstubAllGlobals());
describe("invocation inspection", () => {
  it("correlates repeated IDs by invocation and retains observed routing", () => {
    const groups = invocationGroups(turn, fixture());
    expect(groups).toHaveLength(3);
    expect(groups[0].tools.map((t) => t.id)).toEqual(["exec1", "exec2"]);
    expect(groups[0].tools[0].receiver).toBe(2);
    expect(groups[1].tools[0].receiver).toBe(3);
    expect(groups[0].tools[1].started).toBe(false);
    expect(groups[2].outcome).toBe("Generated final response");
    expect(groups[0].transitions[0]).toContain("model → tools");
  });
  it("distinguishes proposals blocked by limits from executed tools", () => {
    const data = fixture();
    data.tool_executions = [];
    data.runtime_events = [];
    data.run.status = "limit_exceeded";
    const groups = invocationGroups({ ...turn, status: "failed" }, data);
    expect(groups[0].tools[0].requestedOnly).toBe(true);
    expect(groups[0].transitions).toEqual([]);
  });
  it("loads retained records, expands ordered input/output, copies permitted data and switches view", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => fixture() });
    vi.stubGlobal("fetch", fetcher);
    const copy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: copy },
    });
    const { container } = render(
      <Trace turn={turn} recordingMode="full" onClose={() => {}} />,
    );
    await screen.findAllByText("Requested 2 tools");
    const card = container.querySelector(".invocation-card")!;
    expect(card.hasAttribute("open")).toBe(false);
    fireEvent.click(card.querySelector("summary")!);
    fireEvent.click(
      within(card as HTMLElement).getByText("Input", { exact: true }),
    );
    expect(
      within(card as HTMLElement).getByText("1 · SYSTEM"),
    ).toBeInTheDocument();
    expect(
      within(card as HTMLElement).getByText("2 · USER"),
    ).toBeInTheDocument();
    fireEvent.click(
      within(card as HTMLElement).getByText("Output", { exact: true }),
    );
    expect(within(card as HTMLElement).getByText("mixed")).toBeInTheDocument();
    const json = card.querySelector(".inspection-json button")!;
    fireEvent.click(json);
    await waitFor(() => expect(copy).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Expand run details" }));
    expect(container.querySelector(".inspection-expanded")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Raw events" }));
    expect(screen.getByText("EXECUTION FLOW")).toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it("never fetches private inputs in recording-off mode and shows live cancellation", () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    render(
      <Trace
        turn={{
          ...turn,
          status: "cancelled",
          historical: false,
          events: [
            {
              type: "model_started",
              run_id: "run",
              agent: "Cat",
              node: "model",
              model_calls: 1,
              tool_calls: 0,
            },
          ],
        }}
        onClose={() => {}}
      />,
    );
    expect(screen.getAllByText("cancelled").length).toBeGreaterThan(0);
    expect(fetcher).not.toHaveBeenCalled();
    expect(
      screen.getByText(/Temporary · permitted live events only/),
    ).toBeInTheDocument();
  });
  it("renders metadata-only/redacted records without reconstructing content", async () => {
    const data = fixture();
    data.recording_mode = "metadata";
    data.completeness.redacted = true;
    for (const i of data.model_invocations) {
      i.messages = null as never;
      i.response = null as never;
      i.tool_definitions = null as never;
    }
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, json: async () => data }),
    );
    render(<Trace turn={turn} recordingMode="metadata" onClose={() => {}} />);
    await screen.findByText(/Redacted or incomplete content/);
    expect(screen.queryByText("Actual system")).not.toBeInTheDocument();
    expect(screen.getAllByText(/Input content unavailable/)).toHaveLength(3);
  });
  it("ignores stale asynchronous detail responses after selecting another run", async () => {
    let resolve: (value: unknown) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockImplementationOnce(
          () =>
            new Promise((r) => {
              resolve = r;
            }),
        )
        .mockResolvedValue({
          ok: true,
          json: async () => ({
            ...fixture(),
            run: { ...fixture().run, id: "next" },
            model_invocations: [],
          }),
        }),
    );
    const { rerender } = render(
      <Trace turn={turn} recordingMode="full" onClose={() => {}} />,
    );
    rerender(
      <Trace
        turn={{ ...turn, runId: "next" }}
        recordingMode="full"
        onClose={() => {}}
      />,
    );
    resolve({ ok: true, json: async () => fixture() });
    await waitFor(() => expect(screen.getByText("next")).toBeInTheDocument());
    expect(screen.queryByText("Actual system")).not.toBeInTheDocument();
  });
});

it("shows historical PlanCat guidance separately without marking checklist work completed", async () => {
  const recorded = fixture();
  recorded.run.planning = {
    status: "completed",
    provider: "mock",
    model: "planner",
    reasoning_mode: "adaptive",
    applied_thinking: "on",
    duration_seconds: 0.2,
    decision: {
      complexity: "complex",
      thinking: "on",
      justification: "Several constraints",
      checklist: ["Check constraints"],
      constraints: ["Latest budget"],
      missing_information: [],
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => recorded })),
  );
  render(<Trace turn={turn} recordingMode="full" onClose={() => {}} />);
  await screen.findByText("PlanCat · completed");
  fireEvent.click(screen.getByText("PlanCat · completed"));
  expect(screen.getByText("Several constraints")).toBeVisible();
  fireEvent.click(screen.getByText("Execution checklist · advisory"));
  expect(screen.getByText("Check constraints")).toBeVisible();
  expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
});

it("shows metadata-only planner status without reconstructing its missing decision", async () => {
  const recorded = fixture();
  recorded.run.planning = {
    status: "fallback",
    provider: "mock",
    model: "planner",
    reasoning_mode: "adaptive",
    applied_thinking: "off",
    fallback_reason: "invalid_planner_output",
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => recorded })),
  );
  render(<Trace turn={turn} recordingMode="metadata" onClose={() => {}} />);
  await screen.findByText("PlanCat · fallback");
  fireEvent.click(screen.getByText("PlanCat · fallback"));
  expect(screen.getByText(/No retained plan content/)).toBeVisible();
  expect(screen.getByText(/Fallback: invalid_planner_output/)).toBeVisible();
});

it("shows the named route and applied mode in restored traces", async () => {
  const recorded = fixture();
  recorded.run.planning = {
    status: "disabled",
    provider: "mock",
    model: "unused",
    reasoning_mode: "adaptive",
    applied_thinking: "off",
    planner_invoked: false,
    router: {
      status: "completed",
      provider: "lmstudio",
      model: "arch-router-1.5b.gguf",
      route_format: "named_routes",
      selected_route: "thinking_off",
      decision: { requires_thinking: false },
      duration_seconds: 0.15,
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => recorded })),
  );
  render(<Trace turn={turn} recordingMode="full" onClose={() => {}} />);
  fireEvent.click(await screen.findByText("Reasoning Router · completed"));
  expect(screen.getByText("thinking_off")).toBeVisible();
  expect(screen.getByText("named_routes")).toBeVisible();
  expect(screen.getByText(/Applied executor thinking:/)).toHaveTextContent(
    "off",
  );
});

it("identifies historical classifier records without offering a classifier backend", async () => {
  const recorded = fixture();
  recorded.run.planning = {
    status: "disabled",
    provider: "mock",
    model: "unused",
    reasoning_mode: "adaptive",
    applied_thinking: "off",
    router: {
      status: "completed",
      provider: "transformers",
      model: "old-router",
      implementation: "classifier",
      decision: { requires_thinking: false },
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => recorded })),
  );
  render(<Trace turn={turn} recordingMode="full" onClose={() => {}} />);
  fireEvent.click(await screen.findByText("Reasoning Router · completed"));
  expect(screen.getByText("Historical classifier")).toBeVisible();
});

it("shows cache provenance and acknowledgment without inventing invocations", () => {
  render(
    <Trace
      turn={{
        ...turn,
        historical: false,
        runId: undefined,
        modelCalls: 0,
        toolCalls: 0,
        cache: {
          status: "hit",
          source: "exact",
          reviewed_by: "bundled_seed",
          duration_seconds: 0.002,
        },
        acknowledgement: "Hmm, let me think.",
      }}
      recordingMode="full"
      onClose={() => {}}
    />,
  );
  expect(screen.getByText("CacheCat · hit")).toBeInTheDocument();
  expect(screen.getByText("Delivered acknowledgment")).toBeInTheDocument();
  expect(
    screen.getByText("Reviewed cache reply; no model was invoked."),
  ).toBeInTheDocument();
});

it("keeps authored acknowledgment selection metadata distinct from model reasoning", () => {
  render(
    <Trace
      recordingMode="full"
      onClose={() => {}}
      turn={{
        ...turn,
        historical: false,
        runId: undefined,
        acknowledgement: "Let me review those terms.",
        events: [
          {
            type: "acknowledgement",
            run_id: "run",
            agent: "Example",
            node: null,
            model_calls: 1,
            tool_calls: 0,
            acknowledgement_details: {
              source: "semantic_catalog",
              category: "offer",
              selection_seconds: 0.005,
            },
          },
        ],
      }}
    />,
  );
  expect(screen.getByText(/semantic_catalog/)).toBeInTheDocument();
});

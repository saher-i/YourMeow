import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PreferenceLab } from "./PreferenceLab";
const model = {
  provider: "mock",
  name: "fixture",
  base_url: null,
  temperature: null,
  max_tokens: null,
};
const agents = [
  {
    id: "generic",
    name: "Generic",
    description: "Test agent",
    examples: [],
    model,
  },
];
const dataset = {
  id: "dataset",
  name: "Synthetic preferences",
  description: "Fixture collection",
  synthetic: true,
  agent_filter: null,
  created_at: "2026-11-26T00:00:00Z",
};
let label: Record<string, unknown> | null;
let savedBodies: Record<string, unknown>[];
type FixtureResponse = {
  ok: boolean;
  status: number;
  json: () => Promise<unknown>;
};
let fetchMock =
  vi.fn<
    (
      url: string,
      options?: { method?: string; body?: string },
    ) => Promise<FixtureResponse>
  >();
let status: string;
const example = {
  id: "example",
  agent_id: "generic",
  messages: [
    { role: "system", content: "Ask for missing details." },
    { role: "user", content: "My bill is 90." },
  ],
  tools: [],
  context_fingerprint: "hash",
  source: "custom",
};
function payload() {
  return {
    comparison: {
      id: "comparison",
      dataset_id: "dataset",
      example_id: "example",
      status,
      display_order: ["right-id", "left-id"],
      blind: true,
    },
    example,
    label,
    provenance_locked: !label,
    candidates: [
      {
        id: "right-id",
        status:
          status === "generating"
            ? "generating"
            : status === "cancelled"
              ? "cancelled"
              : "completed",
        content_redacted: false,
        response:
          status === "generating"
            ? null
            : {
                content: "What rate are you targeting?",
                tool_calls: [],
                finish_reason: "stop",
              },
        ...(label
          ? { provenance: { requested_model: model, source: "generated" } }
          : {}),
      },
      {
        id: "left-id",
        status:
          status === "generating"
            ? "pending"
            : status === "cancelled"
              ? "cancelled"
              : "completed",
        content_redacted: false,
        response:
          status === "generating"
            ? null
            : {
                content: "",
                tool_calls: [
                  {
                    id: "tool-id",
                    name: "calculate_savings",
                    arguments: { current_bill: 90, target_bill: 0 },
                  },
                ],
                finish_reason: "tool_calls",
              },
        ...(label
          ? {
              provenance: {
                requested_model: { ...model, name: "original-fixture" },
                source: "recorded",
              },
            }
          : {}),
      },
    ],
  };
}
beforeEach(() => {
  localStorage.clear();
  label = null;
  status = "completed";
  savedBodies = [];
  fetchMock = vi.fn(
    async (url: string, options?: { method?: string; body?: string }) => {
      const body = options?.body ? JSON.parse(options.body) : undefined;
      let data: unknown;
      if (url === "/api/preferences/datasets" && options?.method === "POST")
        data = { ...dataset, name: body.name };
      else if (url.startsWith("/api/preferences/datasets?"))
        data = {
          available: true,
          persistent: true,
          items: [
            {
              dataset,
              counts: {
                examples: 1,
                comparisons: 1,
                preferred: label ? 1 : 0,
                tie: 0,
                neither: 0,
                skip: 0,
                unlabeled: label ? 0 : 1,
              },
            },
          ],
        };
      else if (url === "/api/preferences/datasets/dataset")
        data = {
          dataset,
          counts: {
            examples: 1,
            comparisons: 1,
            preferred: 0,
            tie: 0,
            neither: 0,
            skip: 0,
            unlabeled: 1,
          },
          comparisons: [],
          total_filtered: 0,
        };
      else if (url.startsWith("/api/preferences/datasets/dataset?"))
        data = {
          dataset,
          counts: {
            examples: 1,
            comparisons: 1,
            preferred: label ? 1 : 0,
            tie: 0,
            neither: 0,
            skip: 0,
            unlabeled: label ? 0 : 1,
          },
          comparisons: [
            {
              comparison: {
                id: "comparison",
                status,
                created_at: "2026-11-26T00:00:00Z",
              },
              label,
            },
          ],
          total_filtered: 1,
        };
      else if (url.includes("/export"))
        data = {
          statistics: {
            total_examples: 1,
            total_comparisons: 1,
            exported_strict_preferences: 1,
            excluded_examples: 0,
            exclusion_reasons: {},
          },
          jsonl: "{}\n",
          synthetic_included: true,
        };
      else if (url === "/api/sessions?limit=1000")
        data = {
          items: [
            {
              id: "session",
              title: "Recorded session",
              agent_name: "Generic",
              recording_mode: "full",
            },
          ],
        };
      else if (url === "/api/preferences/sources/session")
        data = {
          turns: [
            {
              id: "turn",
              sequence: 1,
              user_message: "Recorded input",
              invocations: [
                {
                  id: "invocation",
                  sequence: 1,
                  eligible: true,
                  messages: example.messages,
                  tools: [],
                  model,
                },
              ],
            },
          ],
        };
      else if (url === "/api/preferences/agents/generic/context")
        data = { system_prompt: "Ask for missing details.", tools: [] };
      else if (url === "/api/preferences/examples") {
        savedBodies.push(body);
        data = example;
      } else if (url === "/api/preferences/comparisons") data = payload();
      else if (url.endsWith("/generate")) data = { status: "accepted" };
      else if (url.endsWith("/cancel")) {
        status = "cancelled";
        data = payload();
      } else if (url.endsWith("/label")) {
        savedBodies.push(body);
        label = {
          ...body,
          revision: ((label?.revision as number) || 0) + 1,
          synthetic: true,
          history: [],
        };
        data = payload();
      } else if (url === "/api/preferences/comparisons/comparison")
        data = payload();
      else throw new Error(`Unexpected test URL ${url}`);
      return { ok: true, status: 200, json: async () => data };
    },
  );
  vi.stubGlobal("fetch", fetchMock);
});
function view(saved = false) {
  localStorage.setItem("yourmeow-preference-dataset", "dataset");
  if (saved)
    localStorage.setItem("yourmeow-preference-comparison", "comparison");
  return render(
    <PreferenceLab agents={agents} onClose={() => {}} onSidebar={() => {}} />,
  );
}

describe("Preference Lab", () => {
  it("validates custom context consent and submits separate model settings", async () => {
    view();
    await screen.findByRole("heading", { name: "Synthetic preferences" });
    fireEvent.change(
      screen.getByLabelText("Comparison prompt", { exact: true }),
      { target: { value: "My bill is 90." } },
    );
    fireEvent.change(
      screen.getByLabelText("Candidate setup 2 temperature", { exact: true }),
      { target: { value: "0.8" } },
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Generate candidates" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("Confirm");
    fireEvent.click(screen.getByLabelText(/Save this input context/));
    fireEvent.click(
      screen.getByRole("button", { name: "Generate candidates" }),
    );
    await screen.findByRole("button", { name: "Choose A" });
    expect(savedBodies[0].message).toBe("My bill is 90.");
    expect(savedBodies[0].acknowledge_persistence).toBe(true);
    const configRequest = fetchMock.mock.calls.find(
      ([url]) => url === "/api/preferences/comparisons",
    )!;
    expect(JSON.parse(configRequest[1]!.body!).config_b.temperature).toBe(0.8);
  });
  it("keeps provenance blind and saves the displayed candidate identity under reversed order", async () => {
    view(true);
    await screen.findByRole("button", { name: "Choose A" });
    expect(screen.queryByText("original-fixture")).not.toBeInTheDocument();
    expect(
      screen.getByText("Not executed", { exact: true }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Choose A" }));
    fireEvent.change(
      screen.getByLabelText("Preference reason", { exact: true }),
      { target: { value: "Synthetic choice" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Save preference" }));
    await screen.findByText("Preference saved · revision 1.", { exact: true });
    expect(savedBodies.at(-1)?.chosen_candidate_id).toBe("right-id");
    expect(savedBodies.at(-1)?.label_source).toBe("human");
    fireEvent.click(
      screen.getByText("Inspect candidate provenance", { exact: false }),
    );
    expect(screen.getByText(/original-fixture/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Tie" }));
    fireEvent.click(screen.getByRole("button", { name: "Save preference" }));
    await screen.findByText("Preference saved · revision 2.", { exact: true });
    expect(savedBodies.at(-1)?.expected_revision).toBe(1);
    expect(savedBodies.at(-1)?.chosen_candidate_id).toBeNull();
  });
  it("chooses an exact recorded invocation without reconstructing visible history", async () => {
    view();
    await screen.findByRole("heading", { name: "Synthetic preferences" });
    fireEvent.click(
      screen.getByRole("button", { name: "Recorded invocation" }),
    );
    fireEvent.change(screen.getByLabelText("Source session", { exact: true }), {
      target: { value: "session" },
    });
    await waitFor(() =>
      expect(
        screen.getByLabelText("Source model invocation", { exact: true }),
      ).toHaveValue("invocation"),
    );
    fireEvent.click(screen.getByLabelText(/Save this input context/));
    fireEvent.click(
      screen.getByRole("button", { name: "Generate candidates" }),
    );
    await screen.findByRole("button", { name: "Choose A" });
    expect(savedBodies[0]).toEqual({
      dataset_id: "dataset",
      invocation_id: "invocation",
      acknowledge_persistence: true,
    });
  });
  it("connects cancellation to the backend and shows export statistics", async () => {
    status = "generating";
    view(true);
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Cancel generation",
      }),
    );
    await screen.findByText(
      "Generation cancelled. Completed candidates were preserved.",
      { exact: true },
    );
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/cancel"))).toBe(
      true,
    );
    fireEvent.click(
      screen.getByLabelText(/Include synthetic records for verification/),
    );
    fireEvent.click(screen.getByRole("button", { name: "Prepare export" }));
    await screen.findByRole("link", { name: "Download JSONL" });
    expect(
      screen.getByRole("link", { name: "Download JSONL" }),
    ).toHaveAttribute(
      "href",
      expect.stringContaining("include_synthetic=true"),
    );
  });
  it("does not apply a stale comparison fetch after selecting another dataset", async () => {
    let release: (value: unknown) => void = () => {};
    const currentFetch = fetchMock;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, options?: object) =>
        url === "/api/preferences/comparisons/comparison"
          ? new Promise((resolve) => {
              release = resolve;
            })
          : currentFetch(url, options),
      ),
    );
    view(true);
    await screen.findByRole("heading", { name: "Synthetic preferences" });
    fireEvent.change(
      screen.getByLabelText("Preference dataset", { exact: true }),
      { target: { value: "" } },
    );
    await act(async () =>
      release({ ok: true, status: 200, json: async () => payload() }),
    );
    expect(
      screen.queryByRole("button", { name: "Choose A" }),
    ).not.toBeInTheDocument();
  });
});

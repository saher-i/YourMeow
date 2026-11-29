import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, it, expect, vi } from "vitest";
import { App } from "./App";
class Socket {
  static OPEN = 1;
  static instance: Socket;
  readyState = 1;
  sent: Record<string, unknown>[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  constructor() {
    Socket.instance = this;
    queueMicrotask(() => this.onopen?.());
  }
  send(raw: string) {
    this.sent.push(JSON.parse(raw));
  }
  close() {}
  emit(data: object) {
    this.onmessage?.({ data: JSON.stringify(data) });
  }
}
const model = {
  provider: "mock",
  name: "echo",
  base_url: null,
  temperature: null,
  max_tokens: null,
};
beforeEach(() => {
  vi.stubGlobal("WebSocket", Socket);
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [
        {
          id: "cat",
          name: "Notebook",
          description: "Your test agent",
          examples: ["Try this"],
          model,
        },
      ],
    }),
  );
  localStorage.clear();
});
describe("chat interactions", () => {
  it("submits once, stops an active run, renders one final answer, and creates a fresh conversation", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "Notebook" });
    const input = screen.getByRole("textbox", { name: "Message" });
    fireEvent.change(input, { target: { value: "hello" } });
    fireEvent.keyDown(input, { key: "Enter" });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(Socket.instance.sent).toHaveLength(1);
    const start = Socket.instance.sent[0];
    act(() =>
      Socket.instance.emit({
        type: "conversation_created",
        conversation_id: "c",
        agent_id: "cat",
        request_id: start.request_id,
      }),
    );
    await waitFor(() => expect(Socket.instance.sent).toHaveLength(2));
    const req = Socket.instance.sent[1];
    expect(req.message).toBe("hello");
    act(() =>
      Socket.instance.emit({
        type: "runtime_event",
        conversation_id: "c",
        request_id: req.request_id,
        run_id: "run",
        event: {
          type: "run_started",
          run_id: "run",
          agent: "Notebook",
          model_calls: 0,
          tool_calls: 0,
        },
      }),
    );
    act(() =>
      Socket.instance.emit({
        type: "runtime_event",
        conversation_id: "c",
        request_id: req.request_id,
        run_id: "run",
        event: {
          type: "model_event",
          run_id: "run",
          agent: "Notebook",
          model_calls: 1,
          tool_calls: 0,
          model_event: { type: "text_delta", delta: "Visible draft" },
        },
      }),
    );
    expect(
      screen.getByText("Streaming draft · awaiting validation"),
    ).toBeInTheDocument();
    expect(screen.getByText("Visible draft")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Stop generation" }));
    expect(Socket.instance.sent.at(-1)?.type).toBe("cancel_run");
    act(() =>
      Socket.instance.emit({
        type: "runtime_event",
        conversation_id: "c",
        request_id: req.request_id,
        run_id: "run",
        event: {
          type: "final_response",
          run_id: "run",
          agent: "Notebook",
          model_calls: 1,
          tool_calls: 0,
          result: {
            status: "completed",
            response: { content: "**Real final**" },
          },
        },
      }),
    );
    act(() =>
      Socket.instance.emit({
        type: "runtime_event",
        conversation_id: "c",
        request_id: req.request_id,
        run_id: "run",
        event: {
          type: "run_completed",
          run_id: "run",
          agent: "Notebook",
          model_calls: 1,
          tool_calls: 0,
          result: { status: "completed" },
        },
      }),
    );
    expect(screen.getByText("Real final")).toBeInTheDocument();
    expect(screen.getAllByText("Real final")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "New chat" }));
    expect(Socket.instance.sent.at(-1)?.type).toBe("start_conversation");
  });
  it("Shift+Enter does not submit, and disconnected inputs are disabled", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "Notebook" });
    const input = screen.getByRole("textbox", { name: "Message" });
    fireEvent.change(input, { target: { value: "line" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: true });
    expect(Socket.instance.sent).toHaveLength(0);
    act(() => Socket.instance.onclose?.());
    expect(input).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("reload");
  });
});

describe("persistent conversations", () => {
  const saved = {
    id: "saved-id",
    agent_id: "cat",
    agent_name: "Notebook",
    title: "Recorded chat",
    recording_mode: "full",
    restorable: true,
    status: "active",
    updated_at: "2026-11-25T00:00:00Z",
  };
  function stored(mode = "full") {
    return {
      session: { ...saved, recording_mode: mode, restorable: mode === "full" },
      active: false,
      runs: [
        {
          run: {
            id: "run-old",
            status: "completed",
            model_config_snapshot: model,
            duration_seconds: 0.2,
            error: null,
            recording_status: "complete",
          },
          turn: {
            id: "turn-old",
            user_message: mode === "full" ? "Original bill" : null,
            final_response:
              mode === "full" ? { content: "Saved final response" } : null,
            status: "completed",
          },
          events: [
            {
              type: "tool_requested",
              run_id: "run-old",
              agent: "Notebook",
              model_calls: 1,
              tool_calls: 0,
              tool_call_id: "call",
              tool_name: "savings",
              tool_call: {
                id: "call",
                name: "savings",
                arguments: { bill: 90 },
              },
            },
            {
              type: "tool_completed",
              run_id: "run-old",
              agent: "Notebook",
              model_calls: 1,
              tool_calls: 1,
              tool_call_id: "call",
              tool_name: "savings",
              tool_result: {
                output: { savings: 25 },
                duration_seconds: 0.01,
                success: true,
              },
            },
            {
              type: "run_completed",
              run_id: "run-old",
              agent: "Notebook",
              model_calls: 2,
              tool_calls: 1,
              result: { status: "completed" },
            },
          ],
        },
      ],
    };
  }
  function mockedFetch(mode = "full") {
    const fallback = fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, options?: object) => {
        if (url.startsWith("/api/sessions?"))
          return Promise.resolve({
            ok: true,
            json: async () => ({
              persistent: true,
              items: [{ ...saved, recording_mode: mode }],
            }),
          });
        if (url === "/api/sessions/saved-id")
          return Promise.resolve({ ok: true, json: async () => stored(mode) });
        return fallback(url, options);
      }),
    );
  }
  it("explicitly selects full recording for new conversations", async () => {
    mockedFetch();
    render(<App />);
    await screen.findByRole("heading", { name: "Notebook" });
    await waitFor(() =>
      expect(
        screen.getByRole("option", { name: "Full · saved locally" }),
      ).toBeEnabled(),
    );
    fireEvent.change(screen.getByLabelText("New chat recording"), {
      target: { value: "full" },
    });
    fireEvent.click(screen.getByRole("button", { name: "New chat" }));
    expect(Socket.instance.sent.at(-1)?.recording_mode).toBe("full");
  });
  it("restores recorded output and real tool cards, then attaches without sending a model request", async () => {
    mockedFetch();
    localStorage.setItem("yourmeow-session", "saved-id");
    render(<App />);
    await screen.findByText("Saved final response");
    expect(
      screen.getByText("Recorded historical run · completed"),
    ).toBeInTheDocument();
    expect(screen.getByText("savings")).toBeInTheDocument();
    fireEvent.click(screen.getByText("savings"));
    expect(screen.getByText(/"savings": 25/)).toBeInTheDocument();
    expect(Socket.instance.sent.some((x) => x.type === "attach_session")).toBe(
      true,
    );
    expect(Socket.instance.sent.some((x) => x.type === "send_message")).toBe(
      false,
    );
    expect(screen.getByRole("link", { name: "Export run" })).toHaveAttribute(
      "href",
      "/api/runs/run-old/export",
    );
  });
  it("keeps metadata history view-only and permits starting a new chat", async () => {
    mockedFetch("metadata");
    localStorage.setItem("yourmeow-session", "saved-id");
    render(<App />);
    await screen.findByText(/Complete original context was not retained/);
    expect(screen.getByRole("textbox", { name: "Message" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "New chat" })).toBeEnabled();
    expect(screen.queryByText("Saved final response")).not.toBeInTheDocument();
  });
});

it("shows exhausted output budgets as a failed answer without a silent retry", async () => {
  render(<App />);
  await screen.findByRole("heading", { name: "Notebook" });
  fireEvent.change(screen.getByRole("textbox", { name: "Message" }), {
    target: { value: "question" },
  });
  fireEvent.keyDown(screen.getByRole("textbox", { name: "Message" }), {
    key: "Enter",
  });
  const start = Socket.instance.sent[0];
  act(() =>
    Socket.instance.emit({
      type: "conversation_created",
      conversation_id: "c",
      agent_id: "cat",
      request_id: start.request_id,
    }),
  );
  await waitFor(() => expect(Socket.instance.sent).toHaveLength(2));
  const request = Socket.instance.sent[1];
  act(() =>
    Socket.instance.emit({
      type: "runtime_event",
      conversation_id: "c",
      agent_id: "cat",
      request_id: request.request_id,
      run_id: "budget-run",
      event: {
        type: "run_started",
        run_id: "budget-run",
        agent: "Notebook",
        model_calls: 0,
        tool_calls: 0,
      },
    }),
  );
  act(() =>
    Socket.instance.emit({
      type: "runtime_event",
      conversation_id: "c",
      agent_id: "cat",
      request_id: request.request_id,
      run_id: "budget-run",
      event: {
        type: "run_failed",
        run_id: "budget-run",
        agent: "Notebook",
        model_calls: 1,
        tool_calls: 0,
        error: "output_budget_exhausted",
        result: { status: "failed", error: "output_budget_exhausted" },
      },
    }),
  );
  expect(
    await screen.findByText(/exhausted its output-token budget/),
  ).toBeInTheDocument();
  expect(Socket.instance.sent).toHaveLength(2);
});

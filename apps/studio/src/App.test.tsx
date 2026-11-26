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

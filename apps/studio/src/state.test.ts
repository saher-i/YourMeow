import { describe, it, expect } from "vitest";
import { initialState, reducer, validateSettings } from "./state";
import type { RuntimeEvent, State, Turn } from "./types";
const model = {
  provider: "mock",
  name: "echo",
  base_url: null,
  temperature: null,
  max_tokens: null,
};
const turn: Turn = {
  id: "req",
  user: "Hello",
  status: "queued",
  tools: {},
  events: [],
  model,
  modelCalls: 0,
  toolCalls: 0,
};
function setup(): State {
  return reducer(
    reducer(initialState, {
      type: "wire",
      data: {
        type: "conversation_created",
        conversation_id: "c",
        agent_id: "cat",
      },
    }),
    { type: "submit", conversationId: "c", turn },
  );
}
function event(
  state: State,
  update: Partial<RuntimeEvent>,
  request = "req",
  run = "r",
): State {
  return reducer(state, {
    type: "wire",
    data: {
      type: "runtime_event",
      conversation_id: "c",
      request_id: request,
      run_id: run,
      event: {
        type: "model_started",
        run_id: run,
        agent: "Cat",
        node: "model",
        model_calls: 1,
        tool_calls: 0,
        ...update,
      },
    },
  });
}
describe("conversation reducer", () => {
  it("does not turn provisional text into a final message and ignores stale request/run IDs", () => {
    let state = setup();
    state = event(state, {
      type: "model_event",
      model_event: { type: "text_delta", delta: "Draft" },
    });
    expect(state.conversations.c.turns[0].answer).toBeUndefined();
    expect(state.conversations.c.turns[0].events).toHaveLength(0);
    expect(
      event(
        state,
        {
          type: "final_response",
          result: { status: "completed", response: { content: "stale" } },
        },
        "old",
      ),
    ).toBe(state);
    expect(event(state, { type: "final_response" }, "req", "wrong")).toBe(
      state,
    );
  });
  it("correlates multiple tool lifecycles and preserves actual data", () => {
    let state = setup();
    for (const id of ["one", "two"]) {
      state = event(state, {
        type: "tool_requested",
        tool_call_id: id,
        tool_name: "sum",
        tool_call: { id, name: "sum", arguments: { a: 1 } },
      });
      state = event(state, {
        type: "tool_started",
        tool_call_id: id,
        tool_name: "sum",
      });
      state = event(state, {
        type: "tool_completed",
        tool_call_id: id,
        tool_name: "sum",
        duration_seconds: 0.05,
        tool_result: {
          tool_call_id: id,
          tool_name: "sum",
          success: true,
          output: { sum: 3 },
          error: null,
          duration_seconds: 0.05,
        },
      });
    }
    const tools = state.conversations.c.turns[0].tools;
    expect(Object.keys(tools)).toHaveLength(2);
    expect(tools["1:one"]).toMatchObject({
      status: "Completed",
      arguments: { a: 1 },
      result: { sum: 3 },
      duration: 0.05,
    });
  });
  it("adds one final answer, accumulates usage only per completed model, and freezes terminal turns", () => {
    let state = setup();
    state = event(state, {
      type: "model_completed",
      usage: { prompt_tokens: 3, completion_tokens: 2, total_tokens: 5 },
    });
    state = event(state, {
      type: "model_completed",
      usage: { prompt_tokens: 4, completion_tokens: 1, total_tokens: 5 },
    });
    state = event(state, {
      type: "final_response",
      result: { status: "completed", response: { content: "Final" } },
    });
    state = event(state, {
      type: "run_completed",
      result: { status: "completed" },
    });
    expect(state.conversations.c.turns[0]).toMatchObject({
      answer: "Final",
      status: "completed",
      usage: { total_tokens: 10 },
    });
    expect(
      event(state, {
        type: "final_response",
        result: { status: "completed", response: { content: "duplicate" } },
      }),
    ).toBe(state);
  });
  it("marks active tools interrupted on cancellation and disconnect", () => {
    let state = event(setup(), {
      type: "tool_started",
      tool_call_id: "one",
      tool_name: "sum",
    });
    const cancelled = reducer(state, {
      type: "wire",
      data: {
        type: "run_cancelled",
        conversation_id: "c",
        request_id: "req",
        run_id: "r",
      },
    });
    expect(cancelled.conversations.c.turns[0].tools["1:one"].status).toBe(
      "Interrupted",
    );
    state = reducer(state, { type: "connection", connected: false });
    expect(state.conversations.c.turns[0].status).toBe("interrupted");
  });
  it("isolates new conversations and marks rejected submissions failed", () => {
    let state = setup();
    state = reducer(state, {
      type: "wire",
      data: {
        type: "error",
        conversation_id: "c",
        request_id: "req",
        error: "invalid_model_config",
      },
    });
    expect(state.conversations.c.turns[0].status).toBe("failed");
    state = reducer(state, {
      type: "wire",
      data: {
        type: "conversation_created",
        conversation_id: "new",
        agent_id: "cat",
      },
    });
    expect(state.conversations.new.turns).toHaveLength(0);
    expect(state.conversations.c.turns).toHaveLength(1);
  });
});
describe("settings", () => {
  it.each([
    { ...model, name: "" },
    { ...model, max_tokens: -1 },
    { ...model, max_tokens: 1.5 },
    { ...model, temperature: NaN },
    { ...model, base_url: "http://user:password@localhost" },
    { ...model, base_url: "javascript:alert(1)" },
  ])("rejects invalid settings %#", (m) =>
    expect(validateSettings(m)).not.toBeNull(),
  );
  it("accepts a local endpoint", () =>
    expect(
      validateSettings({ ...model, base_url: "http://127.0.0.1:1234/v1" }),
    ).toBeNull());
});

it("shows a normalized completed model tool request before execution starts", () => {
  const state = event(setup(), {
    type: "model_event",
    model_event: {
      type: "tool_call_completed",
      tool_call: { id: "ready", name: "sum", arguments: { a: 2 } },
    },
  });
  expect(state.conversations.c.turns[0].tools["1:ready"]).toMatchObject({
    status: "Requested",
    arguments: { a: 2 },
  });
});

it("keeps reused provider tool IDs separate across model turns", () => {
  let state = event(setup(), {
    type: "tool_requested",
    model_calls: 1,
    tool_call_id: "same",
    tool_name: "sum",
    tool_call: { id: "same", name: "sum", arguments: { a: 1 } },
  });
  state = event(state, {
    type: "tool_completed",
    model_calls: 1,
    tool_call_id: "same",
    tool_name: "sum",
    tool_result: {
      tool_call_id: "same",
      tool_name: "sum",
      success: true,
      output: 2,
      error: null,
      duration_seconds: 0.01,
    },
  });
  state = event(state, {
    type: "tool_requested",
    model_calls: 2,
    tool_call_id: "same",
    tool_name: "sum",
    tool_call: { id: "same", name: "sum", arguments: { a: 2 } },
  });
  const cards = Object.values(state.conversations.c.turns[0].tools);
  expect(cards).toHaveLength(2);
  expect(cards.map((c) => c.id)).toEqual(["same", "same"]);
  expect(cards[0].status).toBe("Completed");
  expect(cards[1].status).toBe("Requested");
});

it("does not report partial usage as a complete run total", () => {
  let state = event(setup(), {
    type: "model_completed",
    usage: { prompt_tokens: 3, completion_tokens: 2, total_tokens: 5 },
  });
  state = event(state, { type: "model_completed", model_calls: 2 });
  state = event(state, {
    type: "model_completed",
    model_calls: 3,
    usage: { prompt_tokens: 4, completion_tokens: 1, total_tokens: 5 },
  });
  expect(state.conversations.c.turns[0].usage).toEqual({
    prompt_tokens: null,
    completion_tokens: null,
    total_tokens: null,
  });
});

it("keeps streaming drafts provisional, replaces on final and discards on failure", () => {
  const update = {
    type: "model_event",
    model_event: { type: "text_delta", delta: "Hello" },
  };
  let state = event(setup(), update);
  expect(state.conversations.c.turns[0].draft).toBe("Hello");
  expect(state.conversations.c.turns[0].answer).toBeUndefined();
  const completed = event(state, {
    type: "final_response",
    result: { status: "completed", response: { content: "Hello!" } },
  });
  expect(completed.conversations.c.turns[0].draft).toBeUndefined();
  expect(completed.conversations.c.turns[0].answer).toBe("Hello!");
  const failed = event(state, {
    type: "run_failed",
    result: { status: "failed", error: "invalid_structured_action" },
  });
  expect(failed.conversations.c.turns[0].draft).toBeUndefined();
  expect(failed.conversations.c.turns[0].answer).toBeUndefined();
  const disconnected = reducer(state, { type: "connection", connected: false });
  expect(disconnected.conversations.c.turns[0].draft).toBeUndefined();
  state = event(state, { type: "model_started", model_calls: 2 });
  expect(state.conversations.c.turns[0].draft).toBeUndefined();
});

it("keeps delivered acknowledgment separate after cancellation and restores cache provenance", () => {
  let state = event(setup(), {
    type: "acknowledgement",
    acknowledgement: "Hmm, let me think.",
  });
  expect(state.conversations.c.turns[0].answer).toBeUndefined();
  state = reducer(state, {
    type: "wire",
    data: {
      type: "run_cancelled",
      conversation_id: "c",
      request_id: "req",
      run_id: "r",
    },
  });
  expect(state.conversations.c.turns[0].acknowledgement).toBe(
    "Hmm, let me think.",
  );
  let cached = event(setup(), {
    type: "cache_lookup",
    model_calls: 0,
    cache: {
      status: "hit",
      source: "exact",
      reviewed_by: "seed",
      duration_seconds: 0.002,
    },
  });
  cached = event(cached, {
    type: "final_response",
    model_calls: 0,
    result: { status: "completed", response: { content: "Reviewed reply" } },
  });
  expect(cached.conversations.c.turns[0].cache?.source).toBe("exact");
  expect(cached.conversations.c.turns[0].modelCalls).toBe(0);
  expect(cached.conversations.c.turns[0].usage).toBeUndefined();
});

import type { State, Turn, WireEvent, Usage, Conversation } from "./types";
export const initialState: State = {
  conversations: {},
  activeId: null,
  selectedAgent: null,
  error: null,
  connected: false,
};
export type Action =
  | { type: "restore"; conversation: Conversation }
  | { type: "remove"; id: string }
  | { type: "wire"; data: WireEvent }
  | { type: "submit"; conversationId: string; turn: Turn }
  | { type: "select"; id: string }
  | { type: "agent"; id: string }
  | { type: "connection"; connected: boolean }
  | { type: "error"; message: string | null };
const addUsage = (a: Usage | undefined, b: Usage): Usage => {
  if (a === undefined) return b;
  const sum = (x: number | null, y: number | null) =>
    x === null || y === null ? null : x + y;
  return {
    prompt_tokens: sum(a.prompt_tokens, b.prompt_tokens),
    completion_tokens: sum(a.completion_tokens, b.completion_tokens),
    total_tokens: sum(a.total_tokens, b.total_tokens),
  };
};
export function reducer(state: State, action: Action): State {
  if (action.type === "restore")
    return {
      ...state,
      activeId: action.conversation.id,
      selectedAgent: action.conversation.agentId,
      conversations: {
        ...state.conversations,
        [action.conversation.id]: action.conversation,
      },
      error: null,
    };
  if (action.type === "remove") {
    const conversations = { ...state.conversations };
    delete conversations[action.id];
    return {
      ...state,
      conversations,
      activeId: state.activeId === action.id ? null : state.activeId,
    };
  }
  if (action.type === "error") return { ...state, error: action.message };
  if (action.type === "select")
    return { ...state, activeId: action.id, error: null };
  if (action.type === "agent")
    return { ...state, activeId: null, selectedAgent: action.id, error: null };
  if (action.type === "connection") {
    if (action.connected) return { ...state, connected: true, error: null };
    const conversations = Object.fromEntries(
      Object.entries(state.conversations).map(([id, c]) => [
        id,
        {
          ...c,
          turns: c.turns.map((t) =>
            ["queued", "running"].includes(t.status)
              ? {
                  ...t,
                  status: "interrupted" as const,
                  draft: undefined,
                  tools: Object.fromEntries(
                    Object.entries(t.tools).map(([key, tool]) => [
                      key,
                      ["Requested", "Running"].includes(tool.status)
                        ? { ...tool, status: "Interrupted" as const }
                        : tool,
                    ]),
                  ),
                }
              : t,
          ),
        },
      ]),
    );
    return {
      ...state,
      connected: false,
      conversations,
      error:
        "Connection closed. Conversations are view-only; reload to reconnect.",
    };
  }
  if (action.type === "submit") {
    const c = state.conversations[action.conversationId];
    if (!c) return state;
    return {
      ...state,
      error: null,
      conversations: {
        ...state.conversations,
        [c.id]: {
          ...c,
          title: c.turns.length ? c.title : action.turn.user.slice(0, 42),
          turns: [...c.turns, action.turn],
        },
      },
    };
  }
  const data = action.data;
  if (
    data.type === "conversation_created" &&
    data.conversation_id &&
    state.conversations[data.conversation_id]
  )
    return { ...state, activeId: data.conversation_id, error: null };
  if (
    data.type === "conversation_created" &&
    data.conversation_id &&
    data.agent_id
  )
    return {
      ...state,
      activeId: data.conversation_id,
      selectedAgent: data.agent_id,
      error: null,
      conversations: {
        ...state.conversations,
        [data.conversation_id]: {
          id: data.conversation_id,
          interaction: data.interaction,
          agentId: data.agent_id,
          title: "Untitled conversation",
          recordingMode: data.recording_mode || "off",
          turns: [],
        },
      },
    };
  if (
    data.type === "interaction_state" &&
    data.conversation_id &&
    state.conversations[data.conversation_id]
  ) {
    const c = state.conversations[data.conversation_id];
    return {
      ...state,
      conversations: {
        ...state.conversations,
        [c.id]: { ...c, interaction: data.interaction },
      },
      error: null,
    };
  }
  if (data.type === "error") {
    const c = data.conversation_id
      ? state.conversations[data.conversation_id]
      : undefined;
    const rejected = c?.turns.find(
      (t) => t.id === data.request_id && t.status === "queued",
    );
    const conversations =
      c && rejected
        ? {
            ...state.conversations,
            [c.id]: {
              ...c,
              turns: c.turns.map((t) =>
                t === rejected
                  ? { ...t, status: "failed" as const, error: data.error }
                  : t,
              ),
            },
          }
        : state.conversations;
    return {
      ...state,
      conversations,
      error:
        !data.conversation_id || data.conversation_id === state.activeId
          ? data.error || "Request failed"
          : state.error,
    };
  }
  if (data.warning)
    state = {
      ...state,
      error:
        "Agent execution finished, but recording is incomplete. Inspect storage before continuing.",
    };
  const c = data.conversation_id
    ? state.conversations[data.conversation_id]
    : undefined;
  if (!c) return state;
  const index = c.turns.findIndex((t) => t.id === data.request_id);
  if (index < 0) return state;
  const old = c.turns[index];
  if (!["queued", "running"].includes(old.status)) return state;
  if (old.runId && data.run_id && old.runId !== data.run_id) return state;
  let turn = {
    ...old,
    tools: { ...old.tools },
    events: [...old.events],
    elapsed: data.elapsed_seconds ?? old.elapsed,
  };
  if (data.type === "run_cancelled" || data.type === "run_failed") {
    turn.status = data.type === "run_cancelled" ? "cancelled" : "failed";
    turn.error = data.error;
    turn.draft = undefined;
    const previous = turn.events.at(-1);
    if (previous)
      turn.events.push({
        ...previous,
        type: data.type,
        node: null,
        model_event: undefined,
        usage: undefined,
        result: undefined,
        tool_name: undefined,
        tool_call_id: undefined,
        duration_seconds: undefined,
        error: data.error,
      });
    for (const [id, tool] of Object.entries(turn.tools))
      if (["Requested", "Running"].includes(tool.status))
        turn.tools[id] = { ...tool, status: "Interrupted" };
  } else if (data.type === "runtime_event" && data.event) {
    const event = data.event;
    turn.runId = event.run_id;
    turn.status = "running";
    turn.modelCalls = event.model_calls;
    turn.toolCalls = event.tool_calls;
    if (event.type !== "model_event") turn.events.push(event);
    if (event.type === "acknowledgement" && event.acknowledgement)
      turn.acknowledgement = event.acknowledgement;
    if (event.cache) turn.cache = event.cache;
    if (
      [
        "model_started",
        "model_failed",
        "tool_requested",
        "tool_started",
      ].includes(event.type)
    )
      turn.draft = undefined;
    if (
      event.type === "model_event" &&
      event.model_event?.type === "text_delta" &&
      turn.answer === undefined
    )
      turn.draft = (turn.draft ?? "") + (event.model_event.delta ?? "");
    const readyCall =
      event.model_event?.type === "tool_call_completed"
        ? event.model_event.tool_call
        : undefined;
    if (readyCall && !turn.tools[`${event.model_calls}:${readyCall.id}`])
      turn.tools[`${event.model_calls}:${readyCall.id}`] = {
        id: readyCall.id,
        name: readyCall.name,
        status: "Requested",
        arguments: readyCall.arguments,
      };
    if (event.type === "model_completed") {
      turn.usageModelCalls = (turn.usageModelCalls ?? 0) + 1;
      turn.usage = addUsage(
        turn.usage,
        event.usage ?? {
          prompt_tokens: null,
          completion_tokens: null,
          total_tokens: null,
        },
      );
    }
    if (event.type.startsWith("tool_") && event.tool_call_id) {
      const id = event.tool_call_id;
      const key = `${event.model_calls}:${id}`;
      const previous = turn.tools[key] || {
        id,
        name: event.tool_name || "Tool",
        status: "Requested" as const,
      };
      turn.tools[key] = {
        ...previous,
        status:
          event.type === "tool_started"
            ? "Running"
            : event.type === "tool_completed"
              ? "Completed"
              : event.type === "tool_failed"
                ? "Failed"
                : "Requested",
        arguments: event.tool_call?.arguments ?? previous.arguments,
        result: event.tool_result ? event.tool_result.output : previous.result,
        error: event.tool_result?.error || event.error,
        retryable: event.tool_result?.retryable,
        errorDetails: event.tool_result?.error_details,
        duration: event.duration_seconds ?? previous.duration,
      };
    }
    if (event.type === "final_response") {
      turn.answer = event.result?.response?.content;
      turn.draft = undefined;
    }
    if (event.type === "run_completed" || event.type === "run_failed") {
      turn.status =
        event.result?.status === "completed" ? "completed" : "failed";
      turn.draft = undefined;
      turn.error =
        event.result?.error ||
        event.error ||
        (event.result?.status === "limit_exceeded"
          ? "Execution limit reached"
          : undefined);
      for (const [id, tool] of Object.entries(turn.tools))
        if (["Requested", "Running"].includes(tool.status))
          turn.tools[id] = { ...tool, status: "Interrupted" };
    }
  }
  const turns = [...c.turns];
  turns[index] = turn;
  return {
    ...state,
    conversations: {
      ...state.conversations,
      [c.id]: { ...c, turns, interaction: data.interaction ?? c.interaction },
    },
  };
}
export function validateSettings(model: ModelSettings): string | null {
  if (!model.provider.trim() || !model.name.trim())
    return "Provider and model identifier are required.";
  if (
    model.temperature !== null &&
    (!Number.isFinite(model.temperature) || model.temperature < 0)
  )
    return "Temperature must be zero or greater.";
  if (
    model.max_tokens !== null &&
    (!Number.isInteger(model.max_tokens) || model.max_tokens < 1)
  )
    return "Maximum tokens must be a positive whole number.";
  if (model.base_url) {
    try {
      const u = new URL(model.base_url);
      if (
        !["http:", "https:"].includes(u.protocol) ||
        u.username ||
        u.password ||
        u.search
      )
        return "Use an HTTP URL without credentials or query parameters.";
    } catch {
      return "Enter a valid base URL.";
    }
  }
  return null;
}
export const isLocal = (provider: string) =>
  [
    "mock",
    "ollama",
    "ollama_chat",
    "lmstudio",
    "lm_studio",
    "mlxserve",
  ].includes(provider);
import type { ModelSettings } from "./types";

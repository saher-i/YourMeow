import { useEffect, useReducer, useRef, useState } from "react";
import { initialState, reducer } from "./state";
import type {
  Agent,
  ModelSettings,
  PlanningSettings,
  WireEvent,
  RecordingMode,
  SavedSession,
  SavedConversation,
  Conversation,
} from "./types";
const id = () => crypto.randomUUID();
export function useStudio() {
  const [state, dispatch] = useReducer(reducer, initialState);
  const current = useRef(state);
  current.current = state;
  const [agents, setAgents] = useState<Agent[]>([]);
  const [savedSessions, setSavedSessions] = useState<SavedSession[]>([]);
  const [persistent, setPersistent] = useState(false);
  const [recordingMode, setRecordingMode] = useState<RecordingMode>("off");
  const modeRef = useRef(recordingMode);
  modeRef.current = recordingMode;
  async function refreshSessions() {
    try {
      const response = await fetch("/api/sessions?limit=1000");
      if (!response.ok) return;
      const data = await response.json();
      if (Array.isArray(data.items)) {
        setSavedSessions(data.items);
        setPersistent(data.persistent);
      }
    } catch {
      /* The base Studio can operate without a configured repository. */
    }
  }
  const [creating, setCreating] = useState(false);
  const socket = useRef<WebSocket | null>(null);
  const inflight = useRef(new Map<string, string>());
  const creatingRef = useRef(false);
  const pending = useRef(
    new Map<
      string,
      {
        message?: string;
        model?: ModelSettings;
        allowCloud?: boolean;
        planning?: PlanningSettings | null;
      }
    >(),
  );
  const submitRef = useRef<
    (
      cid: string,
      text: string,
      model: ModelSettings,
      allowCloud: boolean,
      planning?: PlanningSettings | null,
    ) => void
  >(() => {});
  const request = (payload: object) => {
    if (socket.current?.readyState !== WebSocket.OPEN) {
      dispatch({
        type: "error",
        message: "Studio is disconnected. Reload to reconnect.",
      });
      return false;
    }
    socket.current.send(JSON.stringify(payload));
    return true;
  };
  const submit = (
    cid: string,
    text: string,
    model: ModelSettings,
    allowCloud: boolean,
    planning?: PlanningSettings | null,
  ) => {
    if (
      inflight.current.has(cid) ||
      socket.current?.readyState !== WebSocket.OPEN
    )
      return;
    const requestId = id();
    inflight.current.set(cid, requestId);
    dispatch({
      type: "submit",
      conversationId: cid,
      turn: {
        id: requestId,
        user: text,
        status: "queued",
        tools: {},
        events: [],
        model,
        modelCalls: 0,
        toolCalls: 0,
      },
    });
    request({
      type: "send_message",
      request_id: requestId,
      conversation_id: cid,
      message: text,
      model,
      allow_cloud: allowCloud,
      ...(planning ? { planning } : {}),
    });
  };
  submitRef.current = submit;
  useEffect(() => {
    const abort = new AbortController();
    fetch("/api/agents", { signal: abort.signal })
      .then((r) => {
        if (!r.ok) throw new Error();
        return r.json();
      })
      .then((data: Agent[]) => {
        setAgents(data);
        if (data.length) dispatch({ type: "agent", id: data[0].id });
      })
      .catch((e) => {
        if (e.name !== "AbortError")
          dispatch({
            type: "error",
            message:
              "Could not load registered agents. Check the Studio server.",
          });
      });
    const ws = new WebSocket(
      `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/chat`,
    );
    socket.current = ws;
    ws.onopen = () => {
      dispatch({ type: "connection", connected: true });
      void refreshSessions().then(() => {
        const previous = localStorage.getItem("yourmeow-session");
        if (previous) void openSaved(previous);
      });
    };
    ws.onmessage = (e) => {
      let data: WireEvent;
      try {
        data = JSON.parse(e.data);
      } catch {
        return;
      }
      const terminal =
        data.type === "run_cancelled" ||
        data.type === "run_failed" ||
        data.type === "error" ||
        ["run_completed", "run_failed"].includes(data.event?.type || "");
      if (
        terminal &&
        data.conversation_id &&
        inflight.current.get(data.conversation_id) === data.request_id
      )
        inflight.current.delete(data.conversation_id);
      dispatch({ type: "wire", data });
      if (terminal) void refreshSessions();
      if (
        data.type === "conversation_created" &&
        data.recording_mode !== "off" &&
        data.recording_mode &&
        data.conversation_id
      ) {
        localStorage.setItem("yourmeow-session", data.conversation_id);
        void refreshSessions();
      }
      if (
        data.type === "conversation_created" &&
        data.request_id &&
        data.conversation_id
      ) {
        const queued = pending.current.get(data.request_id);
        pending.current.delete(data.request_id);
        setCreating(false);
        creatingRef.current = false;
        if (queued?.message && queued.model)
          submitRef.current(
            data.conversation_id,
            queued.message,
            queued.model,
            queued.allowCloud || false,
            queued.planning,
          );
      }
      if (data.type === "error") {
        setCreating(false);
        creatingRef.current = false;
      }
    };
    ws.onclose = () => {
      setCreating(false);
      pending.current.clear();
      inflight.current.clear();
      creatingRef.current = false;
      dispatch({ type: "connection", connected: false });
    };
    ws.onerror = () =>
      dispatch({
        type: "error",
        message:
          "Unable to connect to Studio. Check that the local server is running.",
      });
    return () => {
      abort.abort();
      ws.onclose = null;
      ws.close();
    };
  }, []);
  function create(
    agentId: string,
    message?: string,
    model?: ModelSettings,
    allowCloud = false,
    planning?: PlanningSettings | null,
    mode?: string,
  ) {
    if (creatingRef.current || socket.current?.readyState !== WebSocket.OPEN)
      return;
    creatingRef.current = true;
    localStorage.removeItem("yourmeow-session");
    const requestId = id();
    pending.current.set(requestId, { message, model, allowCloud, planning });
    setCreating(true);
    if (
      !request({
        type: "start_conversation",
        agent_id: agentId,
        ...(mode ? { mode } : {}),
        request_id: requestId,
        recording_mode: modeRef.current,
      })
    )
      setCreating(false);
  }
  function send(
    text: string,
    agent: Agent,
    model: ModelSettings,
    allowCloud: boolean,
  ) {
    const cid = current.current.activeId;
    const c = cid ? current.current.conversations[cid] : undefined;
    if (c?.readonly) return;
    if (c && c.agentId === agent.id)
      submit(c.id, text, model, allowCloud, agent.planning);
    else create(agent.id, text, model, allowCloud, agent.planning);
  }
  function cancel() {
    const cid = current.current.activeId;
    const c = cid ? current.current.conversations[cid] : undefined;
    const turn = c?.turns.at(-1);
    if (c && turn?.runId)
      request({
        type: "cancel_run",
        request_id: id(),
        conversation_id: c.id,
        run_id: turn.runId,
      });
  }
  async function openSaved(sessionId: string) {
    try {
      const response = await fetch(
        `/api/sessions/${encodeURIComponent(sessionId)}`,
      );
      if (!response.ok) {
        localStorage.removeItem("yourmeow-session");
        throw new Error("Could not open saved session.");
      }
      const data: SavedConversation = await response.json();
      if (data.active)
        throw new Error(
          "This session has an active run. Wait for it to finish or cancel it in its original tab.",
        );
      let restored = initialState;
      restored = reducer(restored, {
        type: "wire",
        data: {
          type: "conversation_created",
          conversation_id: sessionId,
          agent_id: data.session.agent_id,
          recording_mode: data.session.recording_mode,
        },
      });
      for (const item of data.runs) {
        restored = reducer(restored, {
          type: "submit",
          conversationId: sessionId,
          turn: {
            id: item.turn.id,
            user: item.turn.user_message ?? "Message content was not retained.",
            status: "queued",
            tools: {},
            events: [],
            model: {
              provider: item.run.model_config_snapshot.provider,
              name: item.run.model_config_snapshot.name,
              base_url: item.run.model_config_snapshot.base_url ?? null,
              temperature: item.run.model_config_snapshot.temperature ?? null,
              max_tokens: item.run.model_config_snapshot.max_tokens ?? null,
              inference: item.run.model_config_snapshot.inference ?? null,
              tool_calling:
                item.run.model_config_snapshot.tool_calling ?? "native",
            },
            modelCalls: 0,
            toolCalls: 0,
            historical: true,
          },
        });
        for (const event of item.events)
          restored = reducer(restored, {
            type: "wire",
            data: {
              type:
                event.type === "run_cancelled"
                  ? "run_cancelled"
                  : "runtime_event",
              conversation_id: sessionId,
              request_id: item.turn.id,
              run_id: item.run.id,
              event,
            },
          });
        const turn = restored.conversations[sessionId].turns.at(-1)!;
        turn.status =
          item.run.status === "completed"
            ? "completed"
            : item.run.status === "cancelled"
              ? "cancelled"
              : item.run.status === "interrupted"
                ? "interrupted"
                : "failed";
        turn.answer = item.turn.final_response?.content;
        turn.runId = item.run.id;
        turn.recordingStatus = item.run.recording_status;
        turn.modelCalls = item.run.model_calls ?? turn.modelCalls;
        turn.toolCalls = item.run.tool_calls ?? turn.toolCalls;
        if (item.run.usage) {
          turn.usage = item.run.usage;
          turn.usageModelCalls = turn.modelCalls;
        }
        turn.elapsed = item.run.duration_seconds ?? undefined;
        turn.error = item.run.error ?? turn.error;
        for (const tool of Object.values(turn.tools))
          if (["Requested", "Running"].includes(tool.status))
            tool.status = "Interrupted";
      }
      const conversation: Conversation = {
        ...restored.conversations[sessionId],
        interaction: data.interaction,
        title: data.session.title,
        readonly:
          !data.session.restorable || data.session.status === "archived",
      };
      dispatch({ type: "restore", conversation });
      localStorage.setItem("yourmeow-session", sessionId);
      request({
        type: "attach_session",
        conversation_id: sessionId,
        request_id: id(),
      });
    } catch (e) {
      dispatch({
        type: "error",
        message: e instanceof Error ? e.message : "Could not restore session.",
      });
    }
  }
  async function renameSaved(session: SavedSession) {
    const title = window.prompt("Conversation title", session.title);
    if (!title?.trim()) return;
    try {
      const response = await fetch(`/api/sessions/${session.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: title.trim() }),
      });
      if (!response.ok) throw new Error("Could not rename session.");
      await refreshSessions();
    } catch (e) {
      dispatch({ type: "error", message: String(e) });
    }
  }
  async function deleteSaved(session: SavedSession) {
    if (
      !window.confirm(
        `Delete “${session.title}”, its recorded traces, and derived preference comparisons? This cannot be undone.`,
      )
    )
      return;
    try {
      const response = await fetch(`/api/sessions/${session.id}`, {
        method: "DELETE",
      });
      if (!response.ok)
        throw new Error("Could not delete session. Stop any active run first.");
      dispatch({ type: "remove", id: session.id });
      if (localStorage.getItem("yourmeow-session") === session.id)
        localStorage.removeItem("yourmeow-session");
      await refreshSessions();
    } catch (e) {
      dispatch({ type: "error", message: String(e) });
    }
  }
  return {
    interactionAction: (
      action: string,
      payload: Record<string, unknown> = {},
    ) => {
      if (current.current.activeId)
        request({
          type: "interaction_action",
          conversation_id: current.current.activeId,
          request_id: id(),
          action,
          payload,
        });
    },
    state,
    agents,
    dispatch,
    creating,
    create,
    send,
    cancel,
    savedSessions,
    persistent,
    recordingMode,
    setRecordingMode,
    openSaved,
    renameSaved,
    deleteSaved,
  };
}

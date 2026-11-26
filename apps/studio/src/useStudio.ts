import { useEffect, useReducer, useRef, useState } from "react";
import { initialState, reducer } from "./state";
import type { Agent, ModelSettings, WireEvent } from "./types";
const id = () => crypto.randomUUID();
export function useStudio() {
  const [state, dispatch] = useReducer(reducer, initialState);
  const current = useRef(state);
  current.current = state;
  const [agents, setAgents] = useState<Agent[]>([]);
  const [creating, setCreating] = useState(false);
  const socket = useRef<WebSocket | null>(null);
  const inflight = useRef(new Map<string, string>());
  const creatingRef = useRef(false);
  const pending = useRef(
    new Map<
      string,
      { message?: string; model?: ModelSettings; allowCloud?: boolean }
    >(),
  );
  const submitRef = useRef<
    (
      cid: string,
      text: string,
      model: ModelSettings,
      allowCloud: boolean,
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
    ws.onopen = () => dispatch({ type: "connection", connected: true });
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
  ) {
    if (creatingRef.current || socket.current?.readyState !== WebSocket.OPEN)
      return;
    creatingRef.current = true;
    const requestId = id();
    pending.current.set(requestId, { message, model, allowCloud });
    setCreating(true);
    if (
      !request({
        type: "start_conversation",
        agent_id: agentId,
        request_id: requestId,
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
    if (c && c.agentId === agent.id) submit(c.id, text, model, allowCloud);
    else create(agent.id, text, model, allowCloud);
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
  return { state, agents, dispatch, creating, create, send, cancel };
}

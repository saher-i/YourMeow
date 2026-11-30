import { ExecutionStatus } from "./components/ExecutionStatus";
import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  Columns2,
  Download,
  Pencil,
  Trash2,
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  Cat,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  LoaderCircle,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRight,
  Plus,
  Settings2,
  ShieldCheck,
  Square,
  Sun,
  Terminal,
  Workflow,
  X,
} from "lucide-react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useStudio } from "./useStudio";
import { ToolCard } from "./components/ToolCard";
import { Trace } from "./components/Trace";
import { PreferenceLab } from "./components/preferences/PreferenceLab";
import { InteractionPanel } from "./components/InteractionPanel";
import { Settings } from "./components/Settings";
import type { ModelSettings, PlanningSettings } from "./types";
const errorMessages: Record<string, string> = {
  tool_retry_blocked:
    "A tool failed argument validation and was requested again. The retry was blocked; clarify the request in a new turn.",
  model_timeout:
    "The model call exceeded its time limit. No completed response was available; inspect Run details for any retry.",
  invalid_structured_action:
    "The model returned an invalid or incomplete structured action. No tool was executed.",
  invalid_interaction_action:
    "The control was rejected. Check the setup fields, permissions and current session status.",
  output_budget_exhausted:
    "The model exhausted its output-token budget before completing a usable answer. No automatic retry was performed.",
  empty_model_response:
    "The model returned no visible answer or tool request. The run was not successful.",
  model_not_allowed_for_agent:
    "This model is not enabled for the selected agent. Choose its registered model.",
  ConfigurationError:
    "The model or settings were rejected. Make sure the selected model is available on your server, or check its identifier, parameters, and tool support.",
  CapabilityError:
    "Cannot verify the requested inference mode. Check the selected model, server availability, endpoint, and capability support.",
  MalformedToolArgumentsError:
    "The model returned malformed tool arguments. Try a clearer request.",
  InvalidResponseError:
    "The provider returned an incomplete or invalid response.",
  RateLimitError: "Provider rate limit reached. Try again later.",
  LLMError: "The model request failed. Check your provider settings.",
  stale_run: "This run has already finished.",
  unknown_conversation: "This conversation no longer exists. Start a new chat.",
  ConnectionError:
    "The model connection failed. Check the local server and try again.",
  execution_timeout:
    "The run reached its execution time limit. Try a shorter request.",
  cleanup_failed: "The run could not finish cleaning up its resources.",
  execution_failed:
    "The run could not start. Check the registered agent and model server.",
  invalid_model_config: "Check your model settings and base URL.",
  run_active: "This conversation already has an active run.",
  cloud_confirmation_required:
    "Open settings to explicitly allow cloud requests.",
  invalid_message:
    "The server rejected this message. Please reload and try again.",
  ProviderUnavailableError:
    "The model server is unavailable. Check its address and that it is running.",
  RequestTimeoutError:
    "The model request timed out. Check the server and loaded model.",
  AuthenticationError:
    "Provider authentication failed. Check credentials on the Python server.",
};
export function App() {
  const {
    state,
    interactionAction,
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
  } = useStudio();
  const [preferences, setPreferences] = useState(
    () => localStorage.getItem("yourmeow-studio-view") === "preferences",
  );
  function preferenceView(value: boolean) {
    setPreferences(value);
    localStorage.setItem(
      "yourmeow-studio-view",
      value ? "preferences" : "chat",
    );
  }
  const [collapsed, setCollapsed] = useState(false);
  const [mobileSidebar, setMobileSidebar] = useState(false);
  const [trace, setTrace] = useState(false);
  const [traceTurnId, setTraceTurnId] = useState<string | null>(null);
  const [settings, setSettings] = useState(false);
  const [dark, setDark] = useState(
    () => localStorage.getItem("yourmeow-theme") === "dark",
  );
  const [models, setModels] = useState<Record<string, ModelSettings>>({});
  const [plans, setPlans] = useState<Record<string, PlanningSettings>>({});
  const [cloud, setCloud] = useState<Record<string, boolean>>({});
  const [draft, setDraft] = useState("");
  const [copied, setCopied] = useState<string | null>(null);
  const [copyError, setCopyError] = useState(false);
  const [bottom, setBottom] = useState(true);
  const scroll = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const conversation = state.activeId
    ? state.conversations[state.activeId]
    : undefined;
  const agent =
    agents.find(
      (a) => a.id === (conversation?.agentId || state.selectedAgent),
    ) || agents[0];
  const model = agent
    ? models[agent.id] || conversation?.turns.at(-1)?.model || agent.model
    : undefined;
  const interaction = conversation?.interaction;
  const turns = conversation?.turns || [];
  const last = turns.at(-1);
  const active =
    creating || last?.status === "running" || last?.status === "queued";
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("yourmeow-theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => {
    setDraft("");
    setTraceTurnId(null);
    setBottom(true);
    if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [state.activeId]);
  useEffect(() => {
    if (bottom && scroll.current)
      scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [turns, bottom, preferences]);
  useEffect(() => {
    if (textarea.current) {
      textarea.current.style.height = "auto";
      textarea.current.style.height =
        Math.min(textarea.current.scrollHeight, 160) + "px";
    }
  }, [draft, preferences]);
  function submit(text = draft) {
    if (
      !agent ||
      !model ||
      active ||
      !state.connected ||
      !text.trim() ||
      conversation?.readonly ||
      interaction?.can_send === false
    )
      return;
    send(
      text.trim(),
      { ...agent, planning: plans[agent.id] ?? agent.planning },
      model,
      cloud[agent.id] || false,
    );
    setDraft("");
    setBottom(true);
  }
  async function copy(id: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(id);
      setTimeout(() => setCopied(null), 1800);
    } catch {
      setCopyError(true);
    }
  }
  return (
    <div
      className={`studio ${collapsed ? "sidebar-collapsed" : ""} ${mobileSidebar ? "mobile-sidebar-open" : ""}`}
      onKeyDown={(e) => {
        if (e.key === "Escape") setMobileSidebar(false);
      }}
    >
      {mobileSidebar && (
        <button
          className="sidebar-backdrop"
          aria-label="Close workspace sidebar"
          onClick={() => setMobileSidebar(false)}
        />
      )}
      <aside className="sidebar">
        <div className="brand-row">
          <div className="brand-mark">
            <Cat size={21} strokeWidth={1.6} />
          </div>
          {!collapsed && (
            <span className="brand-name">
              YourMeow<span>Studio</span>
            </span>
          )}
          <button
            className="icon-button collapse-control"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? (
              <PanelLeftOpen size={16} />
            ) : (
              <PanelLeftClose size={16} />
            )}
          </button>
        </div>
        {!collapsed && (
          <div className="workspace-name">
            <span className="tiny-dot" />
            Local workspace
            <ChevronDown size={12} />
          </div>
        )}
        <button
          className="new-chat"
          aria-label="New chat"
          disabled={!agent || !state.connected || creating}
          onClick={() => {
            preferenceView(false);
            if (agent) create(agent.id);
            setMobileSidebar(false);
          }}
        >
          <Plus size={17} />
          {!collapsed && (
            <>
              New chat<span className="keycap">＋</span>
            </>
          )}
        </button>
        {!collapsed && (
          <>
            <label className="recording-control">
              New chat recording
              <select
                aria-label="New chat recording"
                value={recordingMode}
                onChange={(e) =>
                  setRecordingMode(
                    e.target.value as "off" | "metadata" | "full",
                  )
                }
              >
                <option value="off">Off · temporary</option>
                <option value="metadata" disabled={!persistent}>
                  Metadata only
                </option>
                <option value="full" disabled={!persistent}>
                  Full · saved locally
                </option>
              </select>
              {!persistent && (
                <small>Start with --session-db to enable saving.</small>
              )}
            </label>
            <div className="sidebar-section">
              <div className="section-label">
                AGENTS<span>{agents.length.toString().padStart(2, "0")}</span>
              </div>
              {agents.map((a) => (
                <button
                  key={a.id}
                  className={`agent-item ${agent?.id === a.id ? "selected" : ""}`}
                  onClick={() => {
                    preferenceView(false);
                    dispatch({ type: "agent", id: a.id });
                    setMobileSidebar(false);
                  }}
                >
                  <Cat size={16} />
                  <span>{a.name}</span>
                  {agent?.id === a.id && (
                    <span className="agent-selected-dot" />
                  )}
                </button>
              ))}
            </div>
            <div className="sidebar-section conversations">
              <div className="section-label">
                CONVERSATIONS<span>Temporary</span>
              </div>
              {Object.values(state.conversations)
                .filter((c) => !c.recordingMode || c.recordingMode === "off")
                .reverse()
                .map((c) => (
                  <button
                    className={`conversation-item ${c.id === state.activeId ? "selected" : ""}`}
                    key={c.id}
                    onClick={() => {
                      preferenceView(false);
                      dispatch({ type: "select", id: c.id });
                      setMobileSidebar(false);
                    }}
                  >
                    <MessageSquare size={14} />
                    <span>{c.title}</span>
                    {c.turns.some((t) => t.status === "running") && (
                      <LoaderCircle size={12} className="spin" />
                    )}
                  </button>
                ))}
              {Object.keys(state.conversations).length === 0 && (
                <p className="sidebar-hint">A fresh start, every time.</p>
              )}
            </div>
            {savedSessions.length > 0 && (
              <div className="sidebar-section saved-conversations">
                <div className="section-label">
                  SAVED LOCALLY<span>{savedSessions.length}</span>
                </div>
                {agents.map((a) => (
                  <div key={a.id}>
                    {savedSessions.some((c) => c.agent_id === a.id) && (
                      <div className="saved-agent-label">{a.name}</div>
                    )}
                    {savedSessions
                      .filter((c) => c.agent_id === a.id)
                      .map((c) => (
                        <div
                          className={`saved-session ${c.id === state.activeId ? "selected" : ""}`}
                          key={c.id}
                        >
                          <button
                            className="saved-session-open"
                            onClick={() => {
                              preferenceView(false);
                              void openSaved(c.id);
                              setMobileSidebar(false);
                            }}
                            title={c.title}
                          >
                            <MessageSquare size={13} />
                            <span>
                              {c.title}
                              <small>
                                {c.recording_mode} ·{" "}
                                {new Date(c.updated_at).toLocaleDateString()}
                              </small>
                            </span>
                          </button>
                          <div className="saved-session-actions">
                            <button
                              aria-label={`Rename ${c.title}`}
                              onClick={() => void renameSaved(c)}
                            >
                              <Pencil size={12} />
                            </button>
                            <a
                              aria-label={`Export ${c.title}`}
                              href={`/api/sessions/${c.id}/export`}
                            >
                              <Download size={12} />
                            </a>
                            <button
                              aria-label={`Delete ${c.title}`}
                              onClick={() => void deleteSaved(c)}
                            >
                              <Trash2 size={12} />
                            </button>
                          </div>
                        </div>
                      ))}
                  </div>
                ))}
              </div>
            )}
          </>
        )}
        <footer className="sidebar-footer">
          <button
            className={`sidebar-action ${preferences ? "selected" : ""}`}
            aria-label="Preferences"
            onClick={() => {
              preferenceView(true);
              setMobileSidebar(false);
            }}
          >
            <Columns2 size={16} />
            {!collapsed && <span>Preferences</span>}
          </button>
          <button
            className="sidebar-action"
            disabled={!agent}
            onClick={() => setSettings(true)}
            aria-label="Settings"
          >
            <Settings2 size={16} />
            {!collapsed && <span>Settings</span>}
          </button>
          <button
            className="sidebar-action"
            onClick={() => setDark(!dark)}
            aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
          >
            {dark ? <Sun size={16} /> : <Moon size={16} />}{" "}
            {!collapsed && (
              <span>{dark ? "Light appearance" : "Dark appearance"}</span>
            )}
          </button>
          {!collapsed && (
            <div className="local-note">
              <ShieldCheck size={14} />
              <span>
                On your machine.
                <br />
                <strong>In your control.</strong>
              </span>
              <span className="version">v0.1</span>
            </div>
          )}
        </footer>
      </aside>
      {preferences && (
        <PreferenceLab
          agents={agents}
          onClose={() => preferenceView(false)}
          onSidebar={() => {
            setCollapsed(false);
            setMobileSidebar(true);
          }}
        />
      )}
      <main
        className="workspace"
        style={preferences ? { display: "none" } : undefined}
      >
        <header className="topbar">
          <button
            className="icon-button mobile-sidebar-button"
            aria-label="Open workspace sidebar"
            onClick={() => {
              setCollapsed(false);
              setMobileSidebar(!mobileSidebar);
            }}
          >
            <PanelLeftOpen size={16} />
          </button>
          <div className="breadcrumb">
            <span>Workspace</span>
            <ChevronRight size={13} />
            <Cat size={14} />
            {agent ? (
              <select
                aria-label="Active agent"
                value={agent.id}
                onChange={(e) =>
                  dispatch({ type: "agent", id: e.target.value })
                }
              >
                {agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            ) : (
              <strong>Agents</strong>
            )}
          </div>
          <div className="topbar-actions">
            {!!agent?.modes?.length && (
              <label className="mode-select">
                Mode
                <select
                  aria-label="Conversation mode"
                  value={interaction?.mode ?? agent.modes[0]?.id ?? ""}
                  disabled={active}
                  onChange={(e) =>
                    create(
                      agent.id,
                      undefined,
                      undefined,
                      false,
                      undefined,
                      e.target.value,
                    )
                  }
                >
                  {agent.modes.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </label>
            )}

            <span
              title="Connection to the local Studio server"
              className={`connection ${state.connected ? "online" : ""}`}
            >
              <span className="tiny-dot" />
              {state.connected ? "Connected" : "Disconnected"}
            </span>
            <button
              className={`trace-toggle ${trace ? "selected" : ""}`}
              onClick={() => {
                setTraceTurnId(null);
                setTrace(!trace);
              }}
              aria-label="Toggle run details"
            >
              <PanelRight size={15} />
              <span>Run details</span>
            </button>
          </div>
        </header>
        {conversation?.readonly && (
          <div className="connection-alert" role="status">
            Historical view · Complete original context was not retained, or
            this session is archived. Start a new chat to continue.
          </div>
        )}
        {state.error && (
          <div role="alert" className="connection-alert">
            {errorMessages[state.error] || state.error}
            {!state.connected ? (
              <button onClick={() => location.reload()}>
                Reconnect
                <ArrowRight size={13} />
              </button>
            ) : (
              <button
                aria-label="Dismiss error"
                onClick={() => dispatch({ type: "error", message: null })}
              >
                <X size={14} />
              </button>
            )}
          </div>
        )}
        <div
          className="conversation-scroll"
          ref={scroll}
          onScroll={(e) => {
            const el = e.currentTarget;
            setBottom(el.scrollHeight - el.scrollTop - el.clientHeight < 90);
          }}
        >
          {turns.length === 0 ? (
            <div className="empty-state">
              <div className="agent-avatar">
                <Cat size={36} strokeWidth={1.25} />
                <span className="avatar-dot" />
              </div>
              <div className="eyebrow">YOUR SPACE TO FIGURE THINGS OUT</div>
              <h1>{agent?.name || "Your next conversation."}</h1>
              <p className="agent-description">
                {interaction?.notice ||
                  agent?.description ||
                  "Register an agent with YourMeow Studio to get started."}
              </p>
              {model && (
                <button
                  className="model-indicator"
                  onClick={() => setSettings(true)}
                >
                  <span className="tiny-dot" />
                  {model.name}
                  <span className="provider-label">{model.provider}</span>
                  <ChevronDown size={12} />
                </button>
              )}
              {!interaction?.plain_text && agent?.examples.length > 0 && (
                <div className="suggestions">
                  <div className="suggestion-caption">
                    A few places to begin
                  </div>
                  {agent.examples.map((example, i) => (
                    <button
                      key={example}
                      disabled={!state.connected || active}
                      onClick={() => submit(example)}
                    >
                      <span className="suggestion-icon">
                        {i % 3 === 0 ? (
                          <ArrowUpRight size={16} />
                        ) : i % 3 === 1 ? (
                          <Workflow size={16} />
                        ) : (
                          <ShieldCheck size={16} />
                        )}
                      </span>
                      <span>{example}</span>
                      <ArrowUpRight size={14} className="suggestion-arrow" />
                    </button>
                  ))}
                </div>
              )}
              <div className="empty-footnote">
                <Terminal size={12} />
                Real agents. Real tools. A little less terminal.
              </div>
            </div>
          ) : (
            <div className="messages">
              <div className="conversation-heading">
                <Cat size={17} />
                <span>{agent?.name}</span>
                <span className="heading-divider" />
                <span>{model?.name}</span>
              </div>
              {turns.map((turn) => (
                <section className="turn" key={turn.id}>
                  <article className="message user-message">
                    <div className="message-label">
                      <span className="user-avatar">
                        {interaction?.plain_text ? "P" : "Y"}
                      </span>
                      {interaction?.user_label ?? "You"}
                    </div>
                    <div className="user-content">{turn.user}</div>
                  </article>
                  <article className="message assistant-message">
                    <div className="message-label">
                      <span className="mini-cat">
                        <Cat size={17} />
                      </span>
                      {agent?.name}
                      <span className="message-model">
                        {turn.cache?.status === "hit"
                          ? "CacheCat · reviewed reply"
                          : `${turn.model.provider} · ${turn.model.name}`}
                      </span>
                    </div>
                    <div className="assistant-body">
                      {turn.historical && (
                        <div className="historical-label">
                          Recorded historical run · {turn.status}
                          {turn.recordingStatus &&
                          turn.recordingStatus !== "complete"
                            ? ` · recording ${turn.recordingStatus}`
                            : ""}
                        </div>
                      )}
                      {turn.runId &&
                        conversation?.recordingMode &&
                        conversation.recordingMode !== "off" && (
                          <a
                            className="run-export"
                            href={`/api/runs/${turn.runId}/export`}
                          >
                            Export run
                          </a>
                        )}
                      {interaction?.plain_text ? (
                        <details className="private-tools">
                          <summary>Internal tools · private</summary>
                          {Object.entries(turn.tools).map(([key, tool]) => (
                            <ToolCard key={key} tool={tool} />
                          ))}
                        </details>
                      ) : (
                        Object.entries(turn.tools).map(([key, tool]) => (
                          <ToolCard key={key} tool={tool} />
                        ))
                      )}
                      {turn.acknowledgement && (
                        <div className="spoken-acknowledgement">
                          <small>Earlier acknowledgment</small>
                          <div className="spoken-response">
                            {turn.acknowledgement}
                          </div>
                        </div>
                      )}
                      {turn.cache?.status === "hit" && (
                        <small className="inspection-note">
                          CacheCat · reviewed reply · no model invocation
                        </small>
                      )}
                      {interaction?.plain_text && turn.answer !== undefined && (
                        <div className="spoken-response">{turn.answer}</div>
                      )}
                      {!interaction?.plain_text &&
                        turn.answer !== undefined && (
                          <div className="markdown">
                            <Markdown
                              remarkPlugins={[remarkGfm]}
                              skipHtml
                              components={{
                                img: ({ alt }) => (
                                  <span>[Image: {alt || "omitted"}]</span>
                                ),
                                a: ({ children, href }) => (
                                  <a
                                    href={href}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                  >
                                    {children}
                                  </a>
                                ),
                              }}
                            >
                              {turn.answer}
                            </Markdown>
                          </div>
                        )}
                      {turn.draft &&
                        ["queued", "running"].includes(turn.status) && (
                          <div className="streaming-draft" role="status">
                            <small>Streaming draft · awaiting validation</small>
                            <div className="spoken-response">{turn.draft}</div>
                          </div>
                        )}
                      {["queued", "running"].includes(turn.status) && (
                        <ExecutionStatus key={turn.id} turn={turn} />
                      )}
                      {["cancelled", "interrupted"].includes(turn.status) && (
                        <div className="interrupted">
                          <Square size={12} />
                          {turn.status === "cancelled"
                            ? "Run cancelled."
                            : "Run interrupted."}{" "}
                          No final response was added.
                        </div>
                      )}
                      {turn.status === "failed" && (
                        <div className="turn-error" role="alert">
                          {errorMessages[turn.error || ""] ||
                            turn.error ||
                            "Run failed. Check the model server and try again."}
                        </div>
                      )}
                      {turn.historical &&
                        !(turn.status === "completed" && turn.answer) && (
                          <button
                            className="run-export"
                            onClick={() => {
                              setTraceTurnId(turn.id);
                              setTrace(true);
                            }}
                          >
                            Inspect recorded run
                          </button>
                        )}
                      {turn.status === "completed" && turn.answer && (
                        <div className="message-actions">
                          <button
                            aria-label="Copy assistant response"
                            onClick={() => copy(turn.id, turn.answer!)}
                          >
                            {copied === turn.id ? (
                              <Check size={13} />
                            ) : (
                              <Copy size={13} />
                            )}
                          </button>
                          <button
                            onClick={() => {
                              setTraceTurnId(turn.id);
                              setTrace(true);
                            }}
                          >
                            <Workflow size={12} />
                            {turn.modelCalls} model{" "}
                            {turn.modelCalls === 1 ? "call" : "calls"}
                            {turn.toolCalls > 0
                              ? ` · ${turn.toolCalls} ${turn.toolCalls === 1 ? "tool" : "tools"}`
                              : ""}
                          </button>
                          {turn.elapsed !== undefined && (
                            <span>{turn.elapsed.toFixed(1)}s</span>
                          )}
                        </div>
                      )}
                    </div>
                  </article>
                </section>
              ))}
              {interaction?.public_messages?.map((message) => (
                <section className="turn" key={message.id}>
                  <article className="message assistant">
                    <div className="message-body">
                      <strong>{agent?.name}</strong>
                      <small> · Simulation confirmation</small>
                      <p className="spoken-response">{message.text}</p>
                    </div>
                  </article>
                </section>
              ))}
            </div>
          )}
        </div>
        {!bottom && (
          <button
            className="jump-bottom"
            aria-label="Scroll to latest message"
            onClick={() => {
              setBottom(true);
              scroll.current?.scrollTo({
                top: scroll.current.scrollHeight,
                behavior: "smooth",
              });
            }}
          >
            <ArrowDown size={16} />
          </button>
        )}
        {interaction && (
          <InteractionPanel
            key={conversation?.id}
            view={interaction}
            disabled={active || !!conversation?.readonly || !state.connected}
            onAction={interactionAction}
          />
        )}
        <div className="composer-area">
          <form
            className={`composer ${active ? "busy" : ""}`}
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
          >
            <textarea
              maxLength={32000}
              ref={textarea}
              aria-label="Message"
              placeholder={
                interaction?.plain_text
                  ? (interaction.placeholder ?? "Enter the next statement…")
                  : agent
                    ? `Message ${agent.name}…`
                    : "Register an agent to begin…"
              }
              value={draft}
              disabled={
                !agent ||
                !state.connected ||
                creating ||
                conversation?.readonly ||
                interaction?.can_send === false
              }
              rows={1}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  submit();
                }
              }}
            />
            <div className="composer-bottom">
              <button
                type="button"
                className="composer-agent"
                disabled={!agent}
                onClick={() => setSettings(true)}
              >
                <Cat size={14} />
                {agent?.name || "No agent"}
                <ChevronDown size={11} />
              </button>
              <span className="composer-mode">
                <Workflow size={12} />
                Tools enabled by agent
              </span>
              {active ? (
                <button
                  type="button"
                  className="send-button stop-button"
                  onClick={cancel}
                  disabled={!last?.runId}
                  aria-label="Stop generation"
                >
                  <Square size={14} fill="currentColor" />
                </button>
              ) : (
                <button
                  className="send-button"
                  type="submit"
                  disabled={
                    !draft.trim() ||
                    !state.connected ||
                    !agent ||
                    interaction?.can_send === false ||
                    conversation?.readonly
                  }
                  aria-label="Send message"
                >
                  <ArrowUp size={17} />
                </button>
              )}
            </div>
          </form>
          <div className="composer-caption">
            <span>
              {conversation?.recordingMode === "full"
                ? "Full recording · saved locally, subject to redaction."
                : conversation?.recordingMode === "metadata"
                  ? "Metadata only · message content is not saved."
                  : "Recording off · temporary conversation."}
            </span>
            <span>
              Enter to send <span className="caption-dot">·</span> Shift + Enter
              for a new line
            </span>
          </div>
        </div>
      </main>
      {trace && !preferences && (
        <Trace
          turn={turns.find((t) => t.id === traceTurnId) || last}
          recordingMode={conversation?.recordingMode}
          onClose={() => setTrace(false)}
        />
      )}
      {settings && agent && model && (
        <Settings
          agent={{ ...agent, planning: plans[agent.id] ?? agent.planning }}
          model={model}
          allowCloud={cloud[agent.id] || false}
          onApply={(m, c, planning) => {
            if (planning) setPlans({ ...plans, [agent.id]: planning });
            setModels({ ...models, [agent.id]: m });
            setCloud({ ...cloud, [agent.id]: c });
          }}
          onClose={() => setSettings(false)}
        />
      )}
      {copyError && (
        <div className="copy-error" role="alert">
          Could not copy. Select the response text to copy it.
          <button onClick={() => setCopyError(false)}>Dismiss</button>
        </div>
      )}
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Columns2,
  Plus,
  Trash2,
  Pencil,
  Download,
  LoaderCircle,
  Square,
  Eye,
  RotateCcw,
  PanelLeftOpen,
  ChevronRight,
  Check,
} from "lucide-react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Agent, ModelSettings, ToolCall } from "../../types";
import { isLocal, validateSettings } from "../../state";

type Dataset = {
  id: string;
  name: string;
  description: string;
  synthetic: boolean;
  created_at: string;
  agent_filter: string | null;
};
type Counts = {
  examples: number;
  comparisons: number;
  preferred: number;
  tie: number;
  neither: number;
  skip: number;
  unlabeled: number;
};
type Summary = { dataset: Dataset; counts: Counts };
type InputMessage = {
  role: string;
  content: string;
  tool_calls?: ToolCall[];
  tool_call_id?: string | null;
};
type Example = {
  id: string;
  agent_id: string;
  messages: InputMessage[];
  tools: { name: string; description: string; input_schema: object }[];
  context_fingerprint: string;
  source: string;
};
type Candidate = {
  id: string;
  status: string;
  response?: {
    content: string;
    tool_calls: ToolCall[];
    finish_reason: string;
  } | null;
  error?: string;
  content_redacted: boolean;
  provenance?: unknown;
};
type Label = {
  revision: number;
  outcome: string;
  chosen_candidate_id: string | null;
  reason: string | null;
  tags: string[];
  synthetic: boolean;
  history: unknown[];
};
type Comparison = {
  requires_cloud_acknowledgement?: boolean;
  generation_error?: string | null;
  comparison: {
    id: string;
    dataset_id: string;
    example_id: string;
    status: string;
    display_order: string[];
    blind: boolean;
  };
  candidates: Candidate[];
  label: Label | null;
  example: Example;
  provenance_locked: boolean;
};
type Detail = Summary & {
  comparisons: {
    comparison: { id: string; status: string; created_at: string };
    label: Label | null;
  }[];
  total_filtered: number;
};
type Invocation = {
  id: string;
  sequence: number;
  eligible: boolean;
  reason?: string;
  messages?: InputMessage[];
  tools?: Example["tools"];
  model?: ModelSettings;
};
type Source = {
  turns: {
    id: string;
    sequence: number;
    user_message: string | null;
    invocations: Invocation[];
  }[];
};
type ExportResult = {
  statistics: {
    total_examples: number;
    total_comparisons: number;
    exported_strict_preferences: number;
    excluded_examples: number;
    excluded_comparisons?: number;
    exclusion_reasons: Record<string, number>;
  };
  jsonl: string;
  synthetic_included: boolean;
};
const tags = [
  "correctness",
  "instruction_following",
  "context_grounding",
  "tool_selection",
  "tool_argument_accuracy",
  "completeness",
  "clarity",
  "conciseness",
  "safety",
  "hallucination",
  "appropriate_clarification",
];

function isLocalDestination(model: ModelSettings): boolean {
  if (!isLocal(model.provider)) return false;
  if (!model.base_url) return true;
  try {
    const hostname = new URL(model.base_url).hostname.toLowerCase();
    return (
      hostname === "localhost" ||
      hostname === "[::1]" ||
      hostname === "::1" ||
      /^127\.\d+\.\d+\.\d+$/.test(hostname)
    );
  } catch {
    return false;
  }
}
function validHistory(value: unknown): value is InputMessage[] {
  return (
    Array.isArray(value) &&
    value.every(
      (item) =>
        item !== null &&
        typeof item === "object" &&
        typeof item.role === "string" &&
        typeof item.content === "string",
    )
  );
}

async function api<T>(url: string, method = "GET", data?: unknown): Promise<T> {
  const response = await fetch(url, {
    method,
    headers:
      data === undefined ? undefined : { "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (!response.ok) {
    let message = "Preference request failed. Check the local server.";
    try {
      const payload = await response.json();
      message =
        typeof payload.detail === "string"
          ? payload.detail
          : Array.isArray(payload.detail)
            ? payload.detail.map((e: { msg: string }) => e.msg).join("; ")
            : message;
    } catch {
      /* No raw server payload is rendered. */
    }
    throw new Error(message);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
function ModelFields({
  title,
  model,
  onChange,
  disabled = false,
  modelLocked = false,
}: {
  title: string;
  model: ModelSettings;
  onChange: (m: ModelSettings) => void;
  disabled?: boolean;
  modelLocked?: boolean;
}) {
  return (
    <fieldset className="candidate-settings" disabled={disabled}>
      <legend>{title}</legend>
      <label>
        Provider
        <input
          aria-label={`${title} provider`}
          disabled={modelLocked}
          value={model.provider}
          onChange={(e) =>
            onChange({
              ...model,
              provider: e.target.value,
              base_url: isLocal(e.target.value) ? model.base_url : null,
            })
          }
        />
      </label>
      <label>
        Model identifier
        <input
          aria-label={`${title} model`}
          disabled={modelLocked}
          value={model.name}
          onChange={(e) => onChange({ ...model, name: e.target.value })}
        />
      </label>
      <label className="wide-field">
        Base URL
        <input
          aria-label={`${title} base URL`}
          value={model.base_url ?? ""}
          placeholder="Provider default"
          onChange={(e) =>
            onChange({ ...model, base_url: e.target.value || null })
          }
        />
      </label>
      <label>
        Temperature
        <input
          aria-label={`${title} temperature`}
          type="number"
          min="0"
          step="0.1"
          value={model.temperature ?? ""}
          placeholder="Default"
          onChange={(e) =>
            onChange({
              ...model,
              temperature:
                e.target.value === "" ? null : Number(e.target.value),
            })
          }
        />
      </label>
      <label>
        Maximum tokens
        <input
          aria-label={`${title} maximum tokens`}
          type="number"
          min="1"
          value={model.max_tokens ?? ""}
          placeholder="Default"
          onChange={(e) =>
            onChange({
              ...model,
              max_tokens: e.target.value === "" ? null : Number(e.target.value),
            })
          }
        />
      </label>
    </fieldset>
  );
}
function Context({
  messages,
  tools,
}: {
  messages: InputMessage[];
  tools: Example["tools"];
}) {
  return (
    <div className="preference-context">
      <details>
        <summary>
          Conversation context <span>{messages.length} messages</span>
        </summary>
        <div className="context-messages">
          {messages.map((m, i) => (
            <div key={i}>
              <span>
                {m.role}
                {m.tool_call_id ? ` · ${m.tool_call_id}` : ""}
              </span>
              <p>{m.content}</p>
              {!!m.tool_calls?.length && (
                <pre>{JSON.stringify(m.tool_calls, null, 2)}</pre>
              )}
            </div>
          ))}
        </div>
      </details>
      <details>
        <summary>
          Available tool definitions <span>{tools.length}</span>
        </summary>
        <pre>{JSON.stringify(tools, null, 2)}</pre>
      </details>
    </div>
  );
}

export function PreferenceLab({
  agents,
  onClose,
  onSidebar,
}: {
  agents: Agent[];
  onClose: () => void;
  onSidebar: () => void;
}) {
  const [summaries, setSummaries] = useState<Summary[]>([]);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [persistent, setPersistent] = useState(false);
  const [datasetId, setDatasetId] = useState(
    () => localStorage.getItem("yourmeow-preference-dataset") || "",
  );
  const [detail, setDetail] = useState<Detail | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [comparisonId, setComparisonId] = useState(
    () => localStorage.getItem("yourmeow-preference-comparison") || "",
  );
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [synthetic, setSynthetic] = useState(false);
  const [inputMode, setInputMode] = useState<"custom" | "recorded">("custom");
  const [agentId, setAgentId] = useState(agents[0]?.id || "");
  const [message, setMessage] = useState("");
  const [history, setHistory] = useState("");
  const [includeTools, setIncludeTools] = useState(true);
  const [agentContext, setAgentContext] = useState<{
    system_prompt: string;
    context_redacted?: boolean;
    tools: Example["tools"];
  } | null>(null);
  const [sessions, setSessions] = useState<
    { id: string; title: string; agent_name: string; recording_mode: string }[]
  >([]);
  const [sessionId, setSessionId] = useState("");
  const [source, setSource] = useState<Source | null>(null);
  const [turnId, setTurnId] = useState("");
  const [invocationId, setInvocationId] = useState("");
  const agent = agents.find((a) => a.id === agentId) || agents[0];
  const [configA, setConfigA] = useState<ModelSettings>(
    agents[0]?.model || {
      provider: "",
      name: "",
      base_url: null,
      temperature: null,
      max_tokens: null,
    },
  );
  const [configB, setConfigB] = useState(configA);
  const [original, setOriginal] = useState(false);
  const [allowCloud, setAllowCloud] = useState(false);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [choice, setChoice] = useState("");
  const [reason, setReason] = useState("");
  const [quality, setQuality] = useState<string[]>([]);
  const [provenance, setProvenance] = useState(false);
  const [filter, setFilter] = useState("all");
  const [offset, setOffset] = useState(0);
  const [exportFormat, setExportFormat] = useState("native");
  const [includeSynthetic, setIncludeSynthetic] = useState(false);
  const [exported, setExported] = useState<ExportResult | null>(null);
  const requestVersion = useRef(0);
  const sourceVersion = useRef(0);
  const selectedDataset = useRef(datasetId);
  selectedDataset.current = datasetId;
  const dataset =
    detail?.dataset ||
    summaries.find((s) => s.dataset.id === datasetId)?.dataset;
  const turn = source?.turns.find((t) => t.id === turnId);
  const invocation = turn?.invocations.find((i) => i.id === invocationId);
  const running =
    !!comparison &&
    ["pending", "generating"].includes(comparison.comparison.status);
  const generating = comparison?.comparison.status === "generating";
  function failed(e: unknown) {
    setError(e instanceof Error ? e.message : "Preference operation failed.");
  }
  async function refresh() {
    const payload = await api<{
      available: boolean;
      persistent: boolean;
      items: Summary[];
    }>("/api/preferences/datasets?limit=1000");
    setAvailable(payload.available);
    setPersistent(payload.persistent);
    setSummaries(payload.items);
  }
  async function refreshDetail(id = datasetId) {
    if (!id) return;
    const result = await api<Detail>(
      `/api/preferences/datasets/${id}?labeling=${filter}&limit=50&offset=${offset}`,
    );
    if (selectedDataset.current === id) setDetail(result);
  }
  useEffect(() => {
    let ignore = false;
    api<{ available: boolean; persistent: boolean; items: Summary[] }>(
      "/api/preferences/datasets?limit=1000",
    )
      .then((data) => {
        if (ignore) return;
        setAvailable(data.available);
        setPersistent(data.persistent);
        setSummaries(data.items);
        if (datasetId && !data.items.some((s) => s.dataset.id === datasetId)) {
          setDatasetId("");
          setComparisonId("");
        }
      })
      .catch((e) => {
        if (!ignore) failed(e);
      });
    return () => {
      ignore = true;
    };
  }, []);
  useEffect(() => {
    let ignore = false;
    if (!datasetId) {
      setDetail(null);
      return;
    }
    localStorage.setItem("yourmeow-preference-dataset", datasetId);
    api<Detail>(
      `/api/preferences/datasets/${datasetId}?labeling=${filter}&limit=50&offset=${offset}`,
    )
      .then((d) => {
        if (!ignore) setDetail(d);
      })
      .catch((e) => {
        if (!ignore) failed(e);
      });
    return () => {
      ignore = true;
    };
  }, [datasetId, filter, offset]);
  useEffect(() => {
    if (!agent || available !== true) return;
    setAgentId(agent.id);
    setConfigA({ ...agent.model });
    setConfigB({ ...agent.model });
    setAllowCloud(false);
    let ignore = false;
    api<{ system_prompt: string; tools: Example["tools"] }>(
      `/api/preferences/agents/${agent.id}/context`,
    )
      .then((data) => {
        if (!ignore) setAgentContext(data);
      })
      .catch((e) => {
        if (!ignore) failed(e);
      });
    return () => {
      ignore = true;
    };
  }, [agent?.id, available]);
  useEffect(() => {
    let ignore = false;
    api<{ items: typeof sessions }>("/api/sessions?limit=1000")
      .then((data) => {
        if (!ignore && Array.isArray(data.items)) setSessions(data.items);
      })
      .catch(() => {});
    return () => {
      ignore = true;
    };
  }, []);
  useEffect(() => {
    const version = ++sourceVersion.current;
    setSource(null);
    setTurnId("");
    setInvocationId("");
    if (!sessionId) return;
    api<Source>(`/api/preferences/sources/${sessionId}`)
      .then((data) => {
        if (version !== sourceVersion.current) return;
        setSource(data);
        const first = data.turns[0];
        if (first) {
          setTurnId(first.id);
          setInvocationId(first.invocations[0]?.id || "");
        }
      })
      .catch((e) => {
        if (version === sourceVersion.current) failed(e);
      });
  }, [sessionId]);
  useEffect(() => {
    if (invocation?.model) {
      setConfigA({ ...invocation.model });
      setConfigB({ ...invocation.model });
    }
  }, [invocationId]);
  useEffect(() => {
    const version = ++requestVersion.current;
    let stopped = false;
    let timeout: ReturnType<typeof setTimeout>;
    if (!comparisonId) {
      setComparison(null);
      return;
    }
    localStorage.setItem("yourmeow-preference-comparison", comparisonId);
    async function poll() {
      try {
        const data = await api<Comparison>(
          `/api/preferences/comparisons/${comparisonId}`,
        );
        if (stopped || version !== requestVersion.current) return;
        if (data.comparison.dataset_id !== selectedDataset.current) return;
        setComparison(data);
        if (
          data.comparison.status === "generating" ||
          data.comparison.status === "pending"
        )
          timeout = setTimeout(poll, 500);
      } catch (e) {
        if (!stopped && version === requestVersion.current) {
          failed(e);
          setComparisonId("");
          localStorage.removeItem("yourmeow-preference-comparison");
        }
      }
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timeout);
    };
  }, [comparisonId]);
  useEffect(() => {
    const label = comparison?.label;
    setChoice(
      label
        ? label.outcome === "preferred"
          ? label.chosen_candidate_id || ""
          : label.outcome
        : "",
    );
    setReason(label?.reason || "");
    setQuality(label?.tags || []);
  }, [comparison?.comparison.id, comparison?.label?.revision]);
  useEffect(() => {
    if (
      comparison &&
      !["pending", "generating"].includes(comparison.comparison.status)
    ) {
      void refreshDetail().catch(failed);
      void refresh().catch(failed);
    }
  }, [comparison?.comparison.id, comparison?.comparison.status]);
  function openComparison(id: string) {
    setError("");
    setNotice("");
    setExported(null);
    setProvenance(false);
    setComparison(null);
    setComparisonId(id);
  }
  function selectDataset(id: string) {
    setDatasetId(id);
    setComparisonId("");
    setComparison(null);
    setDetail(null);
    setOffset(0);
    setError("");
    setNotice("");
    setExported(null);
    localStorage.removeItem("yourmeow-preference-comparison");
  }
  async function saveDataset() {
    if (!name.trim()) {
      setError("Give the dataset a name.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const data = await api<Dataset>(
        editing
          ? `/api/preferences/datasets/${datasetId}`
          : "/api/preferences/datasets",
        editing ? "PATCH" : "POST",
        editing
          ? { name: name.trim(), description }
          : { name: name.trim(), description, synthetic },
      );
      setCreating(false);
      setEditing(false);
      selectDataset(data.id);
      await refresh();
      setNotice("Dataset saved.");
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  async function removeDataset() {
    if (
      !dataset ||
      !window.confirm(
        `Delete “${dataset.name}” and every preference it contains? Exports remain separate copies.`,
      )
    )
      return;
    setBusy(true);
    try {
      await api(`/api/preferences/datasets/${dataset.id}`, "DELETE");
      selectDataset("");
      localStorage.removeItem("yourmeow-preference-dataset");
      await refresh();
      setNotice("Dataset deleted.");
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  async function generateCandidates() {
    setError("");
    setNotice("");
    if (!datasetId) return;
    const useOriginal = inputMode === "recorded" && original;
    const validation =
      (!useOriginal && validateSettings(configA)) || validateSettings(configB);
    if (validation) {
      setError(validation);
      return;
    }
    if (
      !allowCloud &&
      ((!useOriginal && !isLocalDestination(configA)) ||
        !isLocalDestination(configB))
    ) {
      setError(
        "Explicitly acknowledge sending this context to a non-local model.",
      );
      return;
    }
    if (!ack) {
      setError(
        "Confirm that you want to save this context and its candidates locally.",
      );
      return;
    }
    if (inputMode === "recorded" && (!invocation || !invocation.eligible)) {
      setError(invocation?.reason || "Choose an eligible recorded invocation.");
      return;
    }
    if (inputMode === "custom" && !message.trim()) {
      setError("Enter a comparison prompt.");
      return;
    }
    setBusy(true);
    try {
      let structured: unknown[] = [];
      if (history.trim()) {
        const parsed = JSON.parse(history);
        if (!validHistory(parsed))
          throw new Error(
            "Structured history must be an array of messages with string role and content.",
          );
        structured = parsed;
      }
      const example = await api<Example>(
        "/api/preferences/examples",
        "POST",
        inputMode === "recorded"
          ? {
              dataset_id: datasetId,
              invocation_id: invocationId,
              acknowledge_persistence: true,
            }
          : {
              dataset_id: datasetId,
              agent_id: agent?.id,
              message: message.trim(),
              history: structured,
              include_tools: includeTools,
              acknowledge_persistence: true,
            },
      );
      const created = await api<Comparison>(
        "/api/preferences/comparisons",
        "POST",
        {
          example_id: example.id,
          config_a: configA,
          config_b: configB,
          original_a: inputMode === "recorded" && original,
        },
      );
      await api(
        `/api/preferences/comparisons/${created.comparison.id}/generate`,
        "POST",
        { allow_cloud: allowCloud },
      );
      openComparison(created.comparison.id);
      await refreshDetail();
      await refresh();
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  async function cancel() {
    if (!comparison) return;
    setBusy(true);
    try {
      const data = await api<Comparison>(
        `/api/preferences/comparisons/${comparison.comparison.id}/cancel`,
        "POST",
      );
      setComparison(data);
      setNotice("Generation cancelled. Completed candidates were preserved.");
      await refreshDetail();
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  async function regenerate(candidate: Candidate) {
    if (!comparison) return;
    setBusy(true);
    setError("");
    try {
      const data = await api<Comparison>(
        `/api/preferences/comparisons/${comparison.comparison.id}/regenerate`,
        "POST",
        { candidate_id: candidate.id },
      );
      await api(
        `/api/preferences/comparisons/${data.comparison.id}/generate`,
        "POST",
        { allow_cloud: allowCloud },
      );
      openComparison(data.comparison.id);
      await refreshDetail();
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  async function saveLabel() {
    if (!comparison || !choice) return;
    setBusy(true);
    setError("");
    try {
      const outcome = ["tie", "neither", "skip"].includes(choice)
        ? choice
        : "preferred";
      const data = await api<Comparison>(
        `/api/preferences/comparisons/${comparison.comparison.id}/label`,
        "PUT",
        {
          outcome,
          chosen_candidate_id: outcome === "preferred" ? choice : null,
          reason: reason.trim() || null,
          tags: quality,
          expected_revision: comparison.label?.revision || 0,
          label_source: "human",
        },
      );
      setComparison(data);
      setNotice(`Preference saved · revision ${data.label?.revision}.`);
      await refreshDetail();
      await refresh();
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  async function removeComparison() {
    if (
      !comparison ||
      !window.confirm("Delete this comparison and its label history?")
    )
      return;
    setBusy(true);
    try {
      await api(
        `/api/preferences/comparisons/${comparison.comparison.id}`,
        "DELETE",
      );
      setComparisonId("");
      localStorage.removeItem("yourmeow-preference-comparison");
      await refreshDetail();
      await refresh();
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  async function prepareExport() {
    setBusy(true);
    setError("");
    try {
      setExported(
        await api<ExportResult>(
          `/api/preferences/datasets/${datasetId}/export?format=${exportFormat}&include_synthetic=${includeSynthetic}`,
        ),
      );
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  const canCompare = !!comparison?.candidates.every(
    (c) => c.status === "completed" && c.response,
  );
  let customHistory: InputMessage[] = [];
  try {
    const parsed = history.trim() ? JSON.parse(history) : [];
    if (validHistory(parsed)) customHistory = parsed;
  } catch {
    /* Validation is explicit on submit. */
  }
  const preview =
    comparison?.example ||
    (inputMode === "recorded"
      ? invocation?.messages
        ? { messages: invocation.messages, tools: invocation.tools || [] }
        : null
      : agentContext
        ? {
            messages: [
              { role: "system", content: agentContext.system_prompt },
              ...customHistory,
              { role: "user", content: message },
            ],
            tools: includeTools ? agentContext.tools : [],
          }
        : null);
  const exportUrl = `/api/preferences/datasets/${datasetId}/export?format=${exportFormat}&download=true&include_synthetic=${includeSynthetic}`;
  return (
    <main className="workspace preference-workspace">
      <header className="topbar">
        <button
          className="icon-button mobile-sidebar-button"
          aria-label="Open workspace sidebar"
          onClick={onSidebar}
        >
          <PanelLeftOpen size={16} />
        </button>
        <div className="breadcrumb">
          <span>Workspace</span>
          <ChevronRight size={13} />
          <Columns2 size={14} />
          <strong>Preferences</strong>
        </div>
        <button className="preference-back" onClick={onClose}>
          <ArrowLeft size={14} />
          Back to chat
        </button>
      </header>
      <div className="preference-scroll">
        <div className="preference-page">
          <div className="preference-title">
            <div>
              <div className="eyebrow">YOURMEOW STUDIO</div>
              <h1>
                Preference Lab<span className="lab-dot">.</span>
              </h1>
              <p>A space to compare, consider, and choose.</p>
            </div>
            <Columns2 size={32} strokeWidth={1} />
          </div>
          {error && (
            <div className="preference-alert" role="alert">
              {error}
              <button
                onClick={() => setError("")}
                aria-label="Dismiss preference error"
              >
                ×
              </button>
            </div>
          )}
          {notice && (
            <div className="preference-notice" role="status">
              <Check size={14} />
              {notice}
            </div>
          )}
          {available === false ? (
            <div className="preference-empty">
              <h2>Give your preferences a place to stay.</h2>
              <p>
                Start Studio with{" "}
                <code>--session-db ~/.yourmeow/sessions.sqlite3</code> to enable
                local preference datasets.
              </p>
            </div>
          ) : (
            <>
              <div className="dataset-toolbar">
                <label>
                  Dataset
                  <select
                    aria-label="Preference dataset"
                    value={datasetId}
                    onChange={(e) => selectDataset(e.target.value)}
                  >
                    <option value="">All datasets</option>
                    {summaries.map((s) => (
                      <option key={s.dataset.id} value={s.dataset.id}>
                        {s.dataset.name}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  className="lab-button"
                  onClick={() => {
                    setCreating(true);
                    setEditing(false);
                    setName("");
                    setDescription("");
                    setSynthetic(false);
                  }}
                >
                  <Plus size={14} />
                  New dataset
                </button>
                {dataset && (
                  <>
                    <button
                      className="icon-button"
                      aria-label="Edit dataset"
                      onClick={() => {
                        setEditing(true);
                        setCreating(false);
                        setName(dataset.name);
                        setDescription(dataset.description);
                      }}
                    >
                      <Pencil size={14} />
                    </button>
                    <button
                      className="icon-button"
                      aria-label="Delete dataset"
                      onClick={() => void removeDataset()}
                      disabled={busy}
                    >
                      <Trash2 size={14} />
                    </button>
                  </>
                )}
              </div>
              {(creating || editing) && (
                <div className="dataset-editor">
                  <h2>{editing ? "Edit dataset" : "Create a dataset"}</h2>
                  <label>
                    Dataset name
                    <input
                      aria-label="Dataset name"
                      value={name}
                      maxLength={200}
                      onChange={(e) => setName(e.target.value)}
                    />
                  </label>
                  <label>
                    Description
                    <textarea
                      aria-label="Dataset description"
                      value={description}
                      maxLength={4000}
                      onChange={(e) => setDescription(e.target.value)}
                    />
                  </label>
                  {!editing && (
                    <label className="lab-checkbox">
                      <input
                        type="checkbox"
                        checked={synthetic}
                        onChange={(e) => setSynthetic(e.target.checked)}
                      />
                      Synthetic verification dataset · excluded from normal
                      exports
                    </label>
                  )}
                  <div className="lab-row">
                    <button
                      className="lab-primary"
                      onClick={() => void saveDataset()}
                      disabled={busy}
                    >
                      Save dataset
                    </button>
                    <button
                      className="lab-button"
                      onClick={() => {
                        setCreating(false);
                        setEditing(false);
                      }}
                    >
                      Cancel
                    </button>
                  </div>
                  <small>
                    {persistent
                      ? "Stored in your configured local database."
                      : "Temporary in-memory storage; data will not survive application restart."}
                  </small>
                </div>
              )}
              {!datasetId && !creating && (
                <div className="dataset-overview">
                  {summaries.length === 0 ? (
                    <div className="preference-empty">
                      <span>01 / BEGIN A COLLECTION</span>
                      <h2>Every useful choice starts with context.</h2>
                      <p>
                        Create a dataset, then compare two responses to the same
                        model input.
                      </p>
                      <button
                        className="lab-button"
                        onClick={() => {
                          setCreating(true);
                          setName("");
                        }}
                      >
                        Create your first dataset
                        <ArrowRight size={14} />
                      </button>
                    </div>
                  ) : (
                    summaries.map((s) => (
                      <button
                        key={s.dataset.id}
                        className="dataset-row"
                        onClick={() => selectDataset(s.dataset.id)}
                      >
                        <Columns2 size={18} />
                        <span>
                          <strong>{s.dataset.name}</strong>
                          <small>
                            {s.dataset.description ||
                              new Date(
                                s.dataset.created_at,
                              ).toLocaleDateString()}
                            {s.dataset.synthetic
                              ? " · Synthetic verification"
                              : ""}
                          </small>
                        </span>
                        <span>
                          {s.counts.comparisons} comparisons
                          <small>
                            {s.counts.preferred} strict · {s.counts.unlabeled}{" "}
                            unlabeled
                          </small>
                        </span>
                        <ChevronRight size={14} />
                      </button>
                    ))
                  )}
                </div>
              )}
              {dataset && (
                <>
                  <div className="dataset-heading">
                    <h2>{dataset.name}</h2>
                    {dataset.description && <p>{dataset.description}</p>}
                    {dataset.synthetic && (
                      <p className="synthetic-note">
                        Synthetic verification data · automated test selections
                        are not genuine human judgments.
                      </p>
                    )}
                  </div>
                  {detail && (
                    <div className="preference-metrics">
                      {[
                        ["Examples", detail.counts.examples],
                        ["Comparisons", detail.counts.comparisons],
                        ["Strict preferences", detail.counts.preferred],
                        ["Ties", detail.counts.tie],
                        [
                          "Neither / skipped",
                          `${detail.counts.neither} / ${detail.counts.skip}`,
                        ],
                        ["Unlabeled", detail.counts.unlabeled],
                      ].map(([label, value]) => (
                        <div key={label}>
                          <strong>{value}</strong>
                          <span>{label}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {comparison ? (
                    <>
                      <div className="lab-section-heading">
                        <span>THE COMPARISON</span>
                        <div className="lab-row">
                          <button
                            className="lab-button"
                            onClick={() => {
                              setComparisonId("");
                              setComparison(null);
                              localStorage.removeItem(
                                "yourmeow-preference-comparison",
                              );
                              setNotice("");
                            }}
                          >
                            New comparison
                            <Plus size={13} />
                          </button>
                          <button
                            className="icon-button"
                            aria-label="Delete comparison"
                            onClick={() => void removeComparison()}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </div>
                      {preview && (
                        <Context
                          messages={preview.messages}
                          tools={preview.tools}
                        />
                      )}
                      {comparison.generation_error && (
                        <p className="preference-alert" role="alert">
                          Generation stopped: {comparison.generation_error}.
                          Check storage or source availability before trying a
                          new comparison.
                        </p>
                      )}
                      <div className="comparison-caption">
                        <span>Blind comparison · saved display order</span>
                        <span>
                          {comparison.comparison.status === "generating" ? (
                            <>
                              <LoaderCircle size={12} className="spin" />
                              Generating sequentially
                            </>
                          ) : (
                            comparison.comparison.status
                          )}
                        </span>
                      </div>
                      <div className="candidate-columns">
                        {comparison.candidates.map((candidate, index) => (
                          <article
                            className={`preference-candidate ${choice === candidate.id ? "chosen" : ""}`}
                            key={candidate.id}
                            aria-label={`Candidate ${index === 0 ? "A" : "B"}`}
                          >
                            <header>
                              <span className="candidate-letter">
                                {index === 0 ? "A" : "B"}
                              </span>
                              <strong>
                                Candidate {index === 0 ? "A" : "B"}
                              </strong>
                              <small>{candidate.status}</small>
                            </header>
                            <div className="candidate-response">
                              {candidate.response && (
                                <>
                                  <div className="markdown">
                                    <Markdown
                                      remarkPlugins={[remarkGfm]}
                                      skipHtml
                                      components={{
                                        img: ({ alt }) => (
                                          <span>
                                            [Image: {alt || "omitted"}]
                                          </span>
                                        ),
                                        a: ({ href, children }) => (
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
                                      {candidate.response.content}
                                    </Markdown>
                                  </div>
                                  {candidate.response.tool_calls.map((call) => (
                                    <details
                                      className="proposed-tool"
                                      key={call.id}
                                    >
                                      <summary>
                                        <span>{call.name}</span>
                                        <small>Not executed</small>
                                      </summary>
                                      <p>Proposed tool call · {call.id}</p>
                                      <pre>
                                        {JSON.stringify(
                                          call.arguments,
                                          null,
                                          2,
                                        )}
                                      </pre>
                                    </details>
                                  ))}
                                </>
                              )}
                              {["pending", "generating"].includes(
                                candidate.status,
                              ) && (
                                <div className="candidate-pending">
                                  <LoaderCircle
                                    size={17}
                                    className={
                                      candidate.status === "generating"
                                        ? "spin"
                                        : ""
                                    }
                                  />
                                  <span>
                                    {candidate.status === "generating"
                                      ? "Considering this context…"
                                      : "Waiting for generation"}
                                  </span>
                                </div>
                              )}
                              {candidate.error && (
                                <p className="form-error">
                                  {candidate.error} ·{" "}
                                  {candidate.status === "cancelled"
                                    ? "Generation was interrupted."
                                    : "This candidate could not be generated."}
                                </p>
                              )}
                              {candidate.content_redacted && (
                                <p className="form-error">
                                  Sensitive content was redacted. This pair
                                  cannot be exported as a strict preference.
                                </p>
                              )}
                            </div>
                            <footer>
                              {canCompare ? (
                                <button
                                  className="choose-candidate"
                                  aria-pressed={choice === candidate.id}
                                  onClick={() => {
                                    setChoice(candidate.id);
                                    setNotice("");
                                  }}
                                >
                                  <span>
                                    {choice === candidate.id ? (
                                      <Check size={14} />
                                    ) : (
                                      <span className="choice-circle" />
                                    )}
                                  </span>
                                  Choose {index === 0 ? "A" : "B"}
                                </button>
                              ) : ["failed", "cancelled"].includes(
                                  candidate.status,
                                ) ? (
                                <button
                                  className="lab-button"
                                  disabled={busy || generating}
                                  onClick={() => void regenerate(candidate)}
                                >
                                  <RotateCcw size={13} />
                                  Regenerate candidate
                                </button>
                              ) : null}
                            </footer>
                          </article>
                        ))}
                      </div>
                      {comparison.requires_cloud_acknowledgement && (
                        <label className="lab-checkbox">
                          <input
                            type="checkbox"
                            checked={allowCloud}
                            onChange={(e) => setAllowCloud(e.target.checked)}
                            disabled={generating}
                          />
                          I acknowledge sending this saved context to its
                          configured non-local provider.
                        </label>
                      )}
                      {running && (
                        <div className="lab-row candidate-run-controls">
                          {generating ? (
                            <button
                              className="lab-button"
                              disabled={busy}
                              onClick={() => void cancel()}
                            >
                              <Square size={12} />
                              Cancel generation
                            </button>
                          ) : (
                            <button
                              className="lab-primary"
                              onClick={async () => {
                                try {
                                  await api(
                                    `/api/preferences/comparisons/${comparisonId}/generate`,
                                    "POST",
                                    { allow_cloud: allowCloud },
                                  );
                                  setComparisonId("");
                                  setTimeout(
                                    () => setComparisonId(comparisonId),
                                    0,
                                  );
                                } catch (e) {
                                  failed(e);
                                }
                              }}
                            >
                              Generate pending candidates
                            </button>
                          )}
                        </div>
                      )}
                      {!running && (
                        <div className="preference-label">
                          <div className="label-alternatives">
                            {["tie", "neither", "skip"].map((outcome) => (
                              <button
                                className="lab-button"
                                key={outcome}
                                aria-pressed={choice === outcome}
                                disabled={outcome !== "skip" && !canCompare}
                                onClick={() => {
                                  setChoice(outcome);
                                  setNotice("");
                                }}
                              >
                                {outcome === "tie"
                                  ? "Tie"
                                  : outcome === "neither"
                                    ? "Neither acceptable"
                                    : "Skip"}
                              </button>
                            ))}
                          </div>
                          <label>
                            Reason <span>optional, written by you</span>
                            <textarea
                              aria-label="Preference reason"
                              value={reason}
                              maxLength={4000}
                              placeholder="What made the difference?"
                              onChange={(e) => setReason(e.target.value)}
                            />
                          </label>
                          <details className="quality-tags">
                            <summary>
                              Quality tags <span>optional</span>
                            </summary>
                            <div>
                              {tags.map((tag) => (
                                <button
                                  key={tag}
                                  aria-pressed={quality.includes(tag)}
                                  onClick={() =>
                                    setQuality(
                                      quality.includes(tag)
                                        ? quality.filter((t) => t !== tag)
                                        : [...quality, tag],
                                    )
                                  }
                                >
                                  {tag.replaceAll("_", " ")}
                                </button>
                              ))}
                            </div>
                          </details>
                          <div className="save-preference-row">
                            <button
                              className="lab-primary"
                              disabled={!choice || busy}
                              onClick={() => void saveLabel()}
                            >
                              {busy ? (
                                <LoaderCircle size={14} className="spin" />
                              ) : (
                                <Check size={14} />
                              )}
                              Save preference
                            </button>
                            <span>
                              {comparison.label
                                ? `Saved revision ${comparison.label.revision} · human${comparison.label.synthetic ? " · synthetic verification" : ""}`
                                : "Human annotation · no automated judging"}
                            </span>
                          </div>
                        </div>
                      )}
                      {comparison.label ? (
                        <details
                          className="candidate-provenance"
                          open={provenance}
                          onToggle={(e) => setProvenance(e.currentTarget.open)}
                        >
                          <summary>
                            <Eye size={14} />
                            Inspect candidate provenance{" "}
                            <span>after labeling</span>
                          </summary>
                          {comparison.candidates.map((candidate, i) => (
                            <div key={candidate.id}>
                              <h3>
                                Candidate {i === 0 ? "A" : "B"} · {candidate.id}
                              </h3>
                              <pre>
                                {JSON.stringify(candidate.provenance, null, 2)}
                              </pre>
                            </div>
                          ))}
                          {!!comparison.label.history.length && (
                            <div>
                              <h3>Earlier label revisions</h3>
                              <pre>
                                {JSON.stringify(
                                  comparison.label.history,
                                  null,
                                  2,
                                )}
                              </pre>
                            </div>
                          )}
                        </details>
                      ) : (
                        <p className="blind-note">
                          Candidate identity and provenance stay hidden until
                          you save a decision.
                        </p>
                      )}
                    </>
                  ) : (
                    <>
                      <div className="lab-section-heading">
                        <span>01 / CHOOSE THE CONTEXT</span>
                        <div className="lab-segmented">
                          <button
                            aria-pressed={inputMode === "custom"}
                            onClick={() => setInputMode("custom")}
                          >
                            Custom prompt
                          </button>
                          <button
                            aria-pressed={inputMode === "recorded"}
                            onClick={() => setInputMode("recorded")}
                          >
                            Recorded invocation
                          </button>
                        </div>
                      </div>
                      {inputMode === "custom" ? (
                        <div className="input-context-form">
                          <label>
                            Agent
                            <select
                              aria-label="Preference agent"
                              value={agent?.id || ""}
                              onChange={(e) => setAgentId(e.target.value)}
                            >
                              {agents.map((a) => (
                                <option key={a.id} value={a.id}>
                                  {a.name}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            User message
                            <textarea
                              aria-label="Comparison prompt"
                              value={message}
                              maxLength={32000}
                              placeholder="What would you like both candidates to respond to?"
                              onChange={(e) => setMessage(e.target.value)}
                            />
                          </label>
                          <label className="lab-checkbox">
                            <input
                              type="checkbox"
                              checked={includeTools}
                              onChange={(e) =>
                                setIncludeTools(e.target.checked)
                              }
                            />
                            Offer this agent's tool definitions · tools will not
                            execute
                          </label>
                          <details>
                            <summary>
                              Structured conversation history{" "}
                              <span>optional JSON</span>
                            </summary>
                            <textarea
                              aria-label="Structured conversation history"
                              value={history}
                              placeholder='[{"role":"user","content":"Earlier message"},{"role":"assistant","content":"Earlier reply"}]'
                              onChange={(e) => setHistory(e.target.value)}
                            />
                          </details>
                        </div>
                      ) : (
                        <div className="recorded-source-select">
                          <label>
                            Session
                            <select
                              aria-label="Source session"
                              value={sessionId}
                              onChange={(e) => setSessionId(e.target.value)}
                            >
                              <option value="">
                                Select a recorded session
                              </option>
                              {sessions.map((s) => (
                                <option key={s.id} value={s.id}>
                                  {s.agent_name} · {s.title} ·{" "}
                                  {s.recording_mode}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            Turn
                            <select
                              aria-label="Source turn"
                              value={turnId}
                              onChange={(e) => {
                                setTurnId(e.target.value);
                                setInvocationId(
                                  source?.turns.find(
                                    (t) => t.id === e.target.value,
                                  )?.invocations[0]?.id || "",
                                );
                              }}
                            >
                              <option value="">Select a turn</option>
                              {source?.turns.map((t) => (
                                <option key={t.id} value={t.id}>
                                  {t.sequence} ·{" "}
                                  {t.user_message?.slice(0, 65) ||
                                    "Content not retained"}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            Model invocation
                            <select
                              aria-label="Source model invocation"
                              value={invocationId}
                              onChange={(e) => setInvocationId(e.target.value)}
                            >
                              <option value="">
                                Select an exact invocation
                              </option>
                              {turn?.invocations.map((i) => (
                                <option key={i.id} value={i.id}>
                                  {i.sequence} · {i.id.slice(0, 8)}
                                  {i.eligible ? "" : " · unavailable"}
                                </option>
                              ))}
                            </select>
                          </label>
                          {invocation && !invocation.eligible && (
                            <p className="form-error" role="status">
                              {invocation.reason}
                            </p>
                          )}
                          <label className="lab-checkbox">
                            <input
                              type="checkbox"
                              checked={original}
                              onChange={(e) => setOriginal(e.target.checked)}
                            />
                            Compare the original recorded response with one new
                            generation
                          </label>
                        </div>
                      )}
                      {preview && (
                        <Context
                          messages={preview.messages}
                          tools={preview.tools}
                        />
                      )}
                      <div className="lab-section-heading">
                        <span>02 / CONFIGURE TWO CANDIDATES</span>
                        <button
                          className="lab-button"
                          onClick={() => setConfigB({ ...configA })}
                        >
                          Use the same settings
                        </button>
                      </div>
                      <p className="lab-help">
                        Both receive the same ordered messages and tool schemas.
                        Sampling can vary between requests. Display order is
                        randomized after generation.
                      </p>
                      <div className="candidate-configurations">
                        <ModelFields
                          title="Candidate setup 1"
                          modelLocked={!!agent?.allowed_models}
                          model={configA}
                          onChange={setConfigA}
                          disabled={inputMode === "recorded" && original}
                        />
                        <ModelFields
                          title="Candidate setup 2"
                          modelLocked={!!agent?.allowed_models}
                          model={configB}
                          onChange={setConfigB}
                        />
                      </div>
                      <label className="lab-checkbox">
                        <input
                          type="checkbox"
                          checked={allowCloud}
                          onChange={(e) => setAllowCloud(e.target.checked)}
                        />
                        I allow this context to be sent to the selected
                        non-local provider, if any.
                      </label>
                      <label className="lab-checkbox">
                        <input
                          type="checkbox"
                          checked={ack}
                          onChange={(e) => setAck(e.target.checked)}
                        />
                        Save this input context, candidate responses, and my
                        annotations in this dataset.
                      </label>
                      <button
                        className="lab-primary generate-candidates"
                        disabled={busy || !agent || available !== true}
                        onClick={() => void generateCandidates()}
                      >
                        {busy ? (
                          <LoaderCircle size={15} className="spin" />
                        ) : (
                          <Columns2 size={15} />
                        )}
                        Generate candidates
                      </button>
                    </>
                  )}
                  <section className="dataset-comparisons">
                    <div className="lab-section-heading">
                      <span>IN THIS DATASET</span>
                      <select
                        aria-label="Comparison label filter"
                        value={filter}
                        onChange={(e) => {
                          setFilter(e.target.value);
                          setOffset(0);
                        }}
                      >
                        {[
                          "all",
                          "unlabeled",
                          "labeled",
                          "preferred",
                          "tie",
                          "neither",
                          "skip",
                        ].map((f) => (
                          <option key={f} value={f}>
                            {f === "all" ? "All comparisons" : f}
                          </option>
                        ))}
                      </select>
                    </div>
                    {detail?.comparisons.length === 0 && (
                      <p className="lab-help">No comparisons here yet.</p>
                    )}
                    {detail?.comparisons.map((row, i) => (
                      <button
                        className={`comparison-row ${comparisonId === row.comparison.id ? "selected" : ""}`}
                        key={row.comparison.id}
                        onClick={() => openComparison(row.comparison.id)}
                      >
                        <span>{String(offset + i + 1).padStart(2, "0")}</span>
                        <strong>{row.comparison.id.slice(0, 8)}</strong>
                        <span>{row.comparison.status}</span>
                        <small>
                          {row.label
                            ? row.label.outcome === "preferred"
                              ? "Strict preference"
                              : row.label.outcome
                            : "Unlabeled"}
                        </small>
                        <ChevronRight size={13} />
                      </button>
                    ))}
                    {!!detail && detail.total_filtered > 50 && (
                      <div className="lab-row">
                        <button
                          disabled={offset === 0}
                          onClick={() => setOffset(Math.max(0, offset - 50))}
                        >
                          Previous
                        </button>
                        <span>
                          {offset + 1}–
                          {Math.min(offset + 50, detail.total_filtered)}
                        </span>
                        <button
                          disabled={offset + 50 >= detail.total_filtered}
                          onClick={() => setOffset(offset + 50)}
                        >
                          Next
                        </button>
                      </div>
                    )}
                  </section>
                  <section className="preference-export">
                    <div className="lab-section-heading">
                      <span>EXPORT THIS COLLECTION</span>
                      <Download size={14} />
                    </div>
                    <p className="lab-help">
                      Strict preferences only. Native JSONL preserves structured
                      tools. The DPO text format excludes tool-related context
                      and reports why.
                    </p>
                    <div className="lab-row">
                      <select
                        aria-label="Preference export format"
                        value={exportFormat}
                        onChange={(e) => {
                          setExportFormat(e.target.value);
                          setExported(null);
                        }}
                      >
                        <option value="native">Native preference JSONL</option>
                        <option value="dpo">
                          DPO conversational text JSONL
                        </option>
                      </select>
                      <button
                        className="lab-button"
                        disabled={busy}
                        onClick={() => void prepareExport()}
                      >
                        Prepare export
                      </button>
                    </div>
                    {dataset.synthetic && (
                      <label className="lab-checkbox">
                        <input
                          type="checkbox"
                          checked={includeSynthetic}
                          onChange={(e) => {
                            setIncludeSynthetic(e.target.checked);
                            setExported(null);
                          }}
                        />
                        Include synthetic records for verification only · not a
                        human training dataset
                      </label>
                    )}
                    {exported && (
                      <div className="export-summary" role="status">
                        <p>
                          <strong>
                            {exported.statistics.exported_strict_preferences}
                          </strong>{" "}
                          strict preferences exported ·{" "}
                          {exported.statistics.excluded_comparisons ??
                            exported.statistics.excluded_examples}{" "}
                          comparisons excluded ·{" "}
                          {exported.statistics.total_examples} examples
                        </p>
                        {Object.entries(
                          exported.statistics.exclusion_reasons,
                        ).map(([why, count]) => (
                          <p key={why}>
                            {why.replaceAll("_", " ")} · {count}
                          </p>
                        ))}
                        {exported.statistics.exported_strict_preferences >
                          0 && (
                          <a className="lab-button" href={exportUrl}>
                            <Download size={13} />
                            Download JSONL
                          </a>
                        )}
                      </div>
                    )}
                  </section>
                </>
              )}
            </>
          )}
          <footer className="preference-footnote">
            Local preference collection. No tool execution. No training or
            automated judging.
          </footer>
        </div>
      </div>
    </main>
  );
}

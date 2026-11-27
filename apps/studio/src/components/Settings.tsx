import { useEffect, useRef, useState } from "react";
import { X, SlidersHorizontal, ArrowUpRight } from "lucide-react";
import type { Agent, ModelSettings } from "../types";
import { isLocal, validateSettings } from "../state";
function withoutInference(model: ModelSettings): ModelSettings {
  const { inference, ...rest } = model;
  void inference;
  return rest;
}

export function Settings({
  agent,
  model,
  allowCloud,
  onApply,
  onClose,
}: {
  agent: Agent;
  model: ModelSettings;
  allowCloud: boolean;
  onApply: (m: ModelSettings, cloud: boolean) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    return () => previous?.focus();
  }, []);
  const [draft, setDraft] = useState(model);
  const [cloud, setCloud] = useState(allowCloud);
  const [error, setError] = useState<string | null>(null);
  const [available, setAvailable] = useState<string[]>([]);
  const [discovering, setDiscovering] = useState(false);
  const [discoveryError, setDiscoveryError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const lmStudio = ["lmstudio", "lm_studio"].includes(draft.provider);
  const [thinkingModes, setThinkingModes] = useState<string[]>([]);
  const [thinkingDefault, setThinkingDefault] = useState<string | null>(null);
  useEffect(() => {
    setThinkingModes([]);
    setThinkingDefault(null);
    if (!lmStudio || !draft.name.trim()) return;
    let stale = false;
    const abort = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await fetch(
          `/api/agents/${encodeURIComponent(agent.id)}/inference-capabilities`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              provider: draft.provider,
              name: draft.name,
              base_url: draft.base_url,
            }),
            signal: abort.signal,
          },
        );
        const data = await result.json();
        if (!stale && result.ok && Array.isArray(data.thinking_modes)) {
          setThinkingModes(
            data.thinking_modes.filter((v: string) =>
              ["on", "off"].includes(v),
            ),
          );
          setThinkingDefault(data.thinking_default ?? null);
        }
      } catch {
        /* Unsupported discovery never invents a capability. */
      }
    }, 300);
    return () => {
      stale = true;
      clearTimeout(timer);
      abort.abort();
    };
  }, [agent.id, draft.provider, draft.name, draft.base_url, lmStudio]);
  useEffect(() => {
    setAvailable([]);
    setDiscoveryError(null);
    setDiscovering(lmStudio);
    if (!lmStudio) return;
    let stale = false;
    const abort = new AbortController();
    const timer = setTimeout(async () => {
      setDiscovering(true);
      try {
        const result = await fetch(
          `/api/agents/${encodeURIComponent(agent.id)}/models`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              provider: draft.provider,
              base_url: draft.base_url,
            }),
            signal: abort.signal,
          },
        );
        const data = await result.json();
        if (!result.ok)
          throw Error(
            typeof data.detail === "string"
              ? data.detail
              : "Could not discover models. Check the base URL.",
          );
        if (
          !Array.isArray(data.models) ||
          !data.models.every((id: unknown) => typeof id === "string")
        )
          throw Error("Invalid model listing from Studio.");
        if (!stale) setAvailable(data.models);
      } catch (error) {
        if (!stale && !abort.signal.aborted)
          setDiscoveryError((error as Error).message);
      } finally {
        if (!stale) setDiscovering(false);
      }
    }, 250);
    return () => {
      stale = true;
      clearTimeout(timer);
      abort.abort();
    };
  }, [agent.id, draft.provider, draft.base_url, lmStudio, refresh]);
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <section
        className="settings"
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") onClose();
          if (e.key === "Tab") {
            const nodes = dialog.current?.querySelectorAll<HTMLElement>(
              "button:not(:disabled), input:not(:disabled), select:not(:disabled)",
            );
            const first = nodes?.[0],
              last = nodes?.[nodes.length - 1];
            if (e.shiftKey && document.activeElement === first) {
              e.preventDefault();
              last?.focus();
            } else if (!e.shiftKey && document.activeElement === last) {
              e.preventDefault();
              first?.focus();
            }
          }
        }}
      >
        <header>
          <span className="eyebrow">
            <SlidersHorizontal size={13} />
            AGENT SETTINGS
          </span>
          <button
            className="icon-button"
            aria-label="Close settings"
            onClick={onClose}
          >
            <X size={17} />
          </button>
        </header>
        <h2 id="settings-title">Make yourself at home.</h2>
        <p className="muted">
          Model preferences for {agent.name}. Changes apply to your next
          message.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const issue = validateSettings(draft);
            if (issue) {
              setError(issue);
              return;
            }
            if (!isLocal(draft.provider) && !cloud) {
              setError("Confirm cloud requests before using this provider.");
              return;
            }
            onApply(draft, cloud);
            onClose();
          }}
        >
          <label>
            Provider
            <input
              autoFocus
              list="providers"
              value={draft.provider}
              onChange={(e) => {
                setDraft({
                  ...withoutInference(draft),
                  provider: e.target.value,
                  base_url: null,
                });
                setCloud(false);
              }}
            />
            <datalist id="providers">
              {[
                "lmstudio",
                "ollama",
                "openai",
                "anthropic",
                "gemini",
                "mock",
              ].map((p) => (
                <option key={p} value={p} />
              ))}
            </datalist>
          </label>
          {lmStudio && (
            <>
              <label>
                Available models
                <select
                  aria-label="Available LM Studio models"
                  value={available.includes(draft.name) ? draft.name : ""}
                  onChange={(e) =>
                    setDraft({
                      ...withoutInference(draft),
                      name: e.target.value,
                    })
                  }
                >
                  <option value="">
                    {discovering
                      ? "Discovering models…"
                      : "Custom model identifier"}
                  </option>
                  {available.map((id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  ))}
                </select>
              </label>
              <div className="model-discovery-status">
                <span role="status">
                  {discovering
                    ? "Checking LM Studio…"
                    : (discoveryError ??
                      `${available.length} models available. You can also enter a custom identifier below.`)}
                </span>
                <button
                  type="button"
                  className="text-button"
                  disabled={discovering}
                  onClick={() => setRefresh(refresh + 1)}
                >
                  Refresh models
                </button>
              </div>
            </>
          )}
          <label>
            Model identifier
            <input
              value={draft.name}
              onChange={(e) =>
                setDraft({ ...withoutInference(draft), name: e.target.value })
              }
              placeholder="Your loaded model ID"
            />
          </label>
          <label>
            Base URL <span className="optional">optional</span>
            <input
              value={draft.base_url || ""}
              onChange={(e) =>
                setDraft({
                  ...withoutInference(draft),
                  base_url: e.target.value || null,
                })
              }
              placeholder="Provider default"
            />
          </label>
          <div className="field-row">
            <label>
              Temperature
              <input
                type="number"
                min="0"
                step="0.1"
                value={draft.temperature ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    temperature:
                      e.target.value === "" ? null : Number(e.target.value),
                  })
                }
                placeholder="Default"
              />
            </label>
            <label>
              Max output tokens
              <input
                type="number"
                min="1"
                step="1"
                value={draft.max_tokens ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    max_tokens:
                      e.target.value === "" ? null : Number(e.target.value),
                  })
                }
                placeholder="Default"
              />
            </label>
          </div>
          {(thinkingModes.length > 0 || draft.inference?.thinking) && (
            <label>
              Thinking mode
              <select
                aria-label="Thinking mode"
                value={draft.inference?.thinking ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    inference: e.target.value
                      ? { thinking: e.target.value as "on" | "off" }
                      : null,
                  })
                }
              >
                <option value="">
                  Provider default
                  {thinkingDefault ? ` (${thinkingDefault})` : ""}
                </option>
                {thinkingModes.map((mode) => (
                  <option key={mode} value={mode}>
                    {mode === "off"
                      ? "Off · explicit request"
                      : "On · explicit request"}
                  </option>
                ))}
                {draft.inference?.thinking &&
                  !thinkingModes.includes(draft.inference.thinking) && (
                    <option value={draft.inference.thinking}>
                      Unavailable · {draft.inference.thinking}
                    </option>
                  )}
              </select>
              <span className="settings-note">
                Support is advertised by the server. Actual reasoning-token
                observations appear in run details; accepted parameters alone do
                not prove effectiveness.
              </span>
            </label>
          )}
          {!isLocal(draft.provider) && (
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={cloud}
                onChange={(e) => setCloud(e.target.checked)}
              />
              Allow cloud requests, including this conversation’s context.
              Charges may apply.
            </label>
          )}
          <p className="settings-note">
            Credentials stay on the Python server. They are never stored in this
            browser.
          </p>
          {error && (
            <p role="alert" className="form-error">
              {error}
            </p>
          )}
          <footer>
            <button type="button" className="text-button" onClick={onClose}>
              Cancel
            </button>
            <button className="primary" type="submit">
              Apply preferences
              <ArrowUpRight size={15} />
            </button>
          </footer>
        </form>
      </section>
    </div>
  );
}

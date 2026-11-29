import { useEffect, useRef, useState } from "react";
import { X, SlidersHorizontal, ArrowUpRight } from "lucide-react";
import type { Agent, ModelSettings, PlanningSettings } from "../types";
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
  onApply: (
    m: ModelSettings,
    cloud: boolean,
    planning?: PlanningSettings | null,
  ) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    return () => previous?.focus();
  }, []);
  const [draft, setDraft] = useState(model);
  const [planning, setPlanning] = useState(agent.planning);
  const [plannerModels, setPlannerModels] = useState<string[]>([]);
  const [routerModels, setRouterModels] = useState<string[]>([]);
  useEffect(() => {
    const router = planning?.router;
    if (
      !router ||
      !["lmstudio", "lm_studio", "mlxserve"].includes(router.model.provider)
    )
      return;
    const abort = new AbortController();
    void fetch(`/api/agents/${encodeURIComponent(agent.id)}/models`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: abort.signal,
      body: JSON.stringify({
        role: "router",
        provider: router.model.provider,
        base_url: router.model.base_url,
      }),
    })
      .then(async (r) => {
        if (r.ok) {
          const data = await r.json();
          if (!abort.signal.aborted && Array.isArray(data.models))
            setRouterModels(data.models);
        }
      })
      .catch(() => {});
    return () => abort.abort();
  }, [
    agent.id,
    planning?.router?.model.provider,
    planning?.router?.model.base_url,
  ]);
  useEffect(() => {
    if (
      !planning ||
      !["lmstudio", "lm_studio", "mlxserve"].includes(planning.model.provider)
    )
      return;
    const abort = new AbortController();
    void fetch(`/api/agents/${encodeURIComponent(agent.id)}/models`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        role: "planner",
        provider: planning.model.provider,
        base_url: planning.model.base_url,
      }),
      signal: abort.signal,
    })
      .then(async (r) => {
        if (r.ok) {
          const data = await r.json();
          if (!abort.signal.aborted && Array.isArray(data.models))
            setPlannerModels(data.models);
        }
      })
      .catch(() => {});
    return () => abort.abort();
  }, [agent.id, planning?.model.provider, planning?.model.base_url]);
  const [plannerThinkingModes, setPlannerThinkingModes] = useState<string[]>(
    [],
  );
  useEffect(() => {
    setPlannerThinkingModes([]);
    if (
      !planning ||
      !["lmstudio", "lm_studio", "mlxserve"].includes(planning.model.provider)
    )
      return;
    const abort = new AbortController();
    void fetch(
      `/api/agents/${encodeURIComponent(agent.id)}/inference-capabilities`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: abort.signal,
        body: JSON.stringify({
          role: "planner",
          provider: planning.model.provider,
          name: planning.model.name,
          base_url: planning.model.base_url,
        }),
      },
    )
      .then(async (r) => {
        if (r.ok) {
          const d = await r.json();
          if (!abort.signal.aborted && Array.isArray(d.thinking_modes))
            setPlannerThinkingModes(
              d.thinking_modes.filter((m: string) => ["on", "off"].includes(m)),
            );
        }
      })
      .catch(() => {});
    return () => abort.abort();
  }, [
    agent.id,
    planning?.model.provider,
    planning?.model.name,
    planning?.model.base_url,
  ]);
  const [cloud, setCloud] = useState(allowCloud);
  const [error, setError] = useState<string | null>(null);
  const [available, setAvailable] = useState<string[]>([]);
  const [discovering, setDiscovering] = useState(false);
  const [discoveryError, setDiscoveryError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const localDiscovery = ["lmstudio", "lm_studio", "mlxserve"].includes(
    draft.provider,
  );
  const [thinkingModes, setThinkingModes] = useState<string[]>([]);
  const [thinkingDefault, setThinkingDefault] = useState<string | null>(null);
  useEffect(() => {
    setThinkingModes([]);
    setThinkingDefault(null);
    if (!localDiscovery || !draft.name.trim()) return;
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
  }, [agent.id, draft.provider, draft.name, draft.base_url, localDiscovery]);
  useEffect(() => {
    setAvailable([]);
    setDiscoveryError(null);
    setDiscovering(localDiscovery);
    if (!localDiscovery) return;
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
  }, [agent.id, draft.provider, draft.base_url, localDiscovery, refresh]);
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
            if (planning) {
              if (
                planning.reasoning_mode === "adaptive" &&
                planning.router?.enabled
              ) {
                const routerIssue = validateSettings(planning.router.model);
                if (routerIssue) {
                  setError(`Router: ${routerIssue}`);
                  return;
                }
                if (!isLocal(planning.router.model.provider) && !cloud) {
                  setError("Confirm cloud requests before using this router.");
                  return;
                }
              }
              const plannerIssue = validateSettings(planning.model);
              if (plannerIssue) {
                setError(`Planner: ${plannerIssue}`);
                return;
              }
              if (
                planning.enabled &&
                !isLocal(planning.model.provider) &&
                !cloud
              ) {
                setError("Confirm cloud requests before using this planner.");
                return;
              }
            }
            if (planning) onApply(draft, cloud, planning);
            else onApply(draft, cloud);
            onClose();
          }}
        >
          <label>
            Tool calling strategy
            <select
              aria-label="Tool calling strategy"
              value={draft.tool_calling ?? "native"}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  tool_calling: e.target.value as "native" | "structured",
                })
              }
            >
              <option value="native">Native tools</option>
              <option value="structured">
                Structured actions · JSON envelope
              </option>
            </select>
            <small>
              The backend constrains the JSON envelope. YourMeow validates every
              tool argument before execution. Invalid or partial actions never
              execute.
            </small>
          </label>
          <label>
            Provider
            <input
              autoFocus
              disabled={!!agent.allowed_models}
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
                "mlxserve",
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
          {localDiscovery && (
            <>
              <label>
                Available models
                <select
                  aria-label={
                    draft.provider === "mlxserve"
                      ? "Available MLX Serve models"
                      : "Available LM Studio models"
                  }
                  value={available.includes(draft.name) ? draft.name : ""}
                  onChange={(e) =>
                    setDraft({
                      ...withoutInference(draft),
                      name: e.target.value,
                    })
                  }
                >
                  {!agent.allowed_models && (
                    <option value="">
                      {discovering
                        ? "Discovering models…"
                        : "Custom model identifier"}
                    </option>
                  )}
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
                    ? "Checking local model server…"
                    : (discoveryError ??
                      (agent.allowed_models
                        ? available.length
                          ? `${available.length} registered models available.`
                          : "No registered models are available. Check the selected model on your local server."
                        : `${available.length} models available. You can also enter a custom identifier below.`))}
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
              disabled={!!agent.allowed_models}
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
          {!planning &&
            (thinkingModes.length > 0 || draft.inference?.thinking) && (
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
                  observations appear in run details; accepted parameters alone
                  do not prove effectiveness.
                </span>
              </label>
            )}
          {planning && (
            <fieldset className="planning-settings">
              <legend>Reasoning and optional planning</legend>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  aria-label="Enable PlanCat"
                  checked={planning.enabled}
                  onChange={(e) =>
                    setPlanning({
                      ...planning,
                      enabled: e.target.checked,
                      reasoning_mode:
                        !e.target.checked &&
                        !planning.router?.enabled &&
                        planning.reasoning_mode === "adaptive"
                          ? "configured"
                          : e.target.checked &&
                              planning.reasoning_mode === "configured"
                            ? "adaptive"
                            : planning.reasoning_mode,
                    })
                  }
                />
                Enable PlanCat
              </label>
              {planning.router && (
                <fieldset className="planning-settings">
                  <legend>Lightweight Reasoning Router</legend>
                  <label className="checkbox-label">
                    <input
                      type="checkbox"
                      aria-label="Enable Reasoning Router"
                      checked={planning.router.enabled}
                      onChange={(e) =>
                        setPlanning({
                          ...planning,
                          router: {
                            ...planning.router!,
                            enabled: e.target.checked,
                          },
                          reasoning_mode:
                            !e.target.checked &&
                            !planning.enabled &&
                            planning.reasoning_mode === "adaptive"
                              ? "configured"
                              : e.target.checked &&
                                  planning.reasoning_mode === "configured"
                                ? "adaptive"
                                : planning.reasoning_mode,
                        })
                      }
                    />
                    Enable Reasoning Router
                  </label>
                  <p className="settings-note">
                    Binary decision only. Adaptive uses its thinking decision;
                    failures request ON. Explicit ON/OFF skips this call.
                  </p>
                  <p className="settings-note">
                    Router output format: named routes.
                  </p>
                  <label>
                    Router model
                    <select
                      aria-label="Router model"
                      value={planning.router.model.name}
                      onChange={(e) => {
                        const preset = agent.router_models?.find(
                          (m) =>
                            m.name === e.target.value &&
                            m.provider === planning.router!.model.provider,
                        );
                        setPlanning({
                          ...planning,
                          router: {
                            ...planning.router!,
                            model: preset
                              ? {
                                  ...preset,
                                  base_url: planning.router!.model.base_url,
                                }
                              : {
                                  ...planning.router!.model,
                                  name: e.target.value,
                                  inference: null,
                                },
                          },
                        });
                      }}
                    >
                      {[
                        ...new Set([
                          planning.router.model.name,
                          ...(agent.router_models ?? [])
                            .filter(
                              (m) =>
                                m.provider === planning.router!.model.provider,
                            )
                            .map((m) => m.name),
                          ...routerModels,
                        ]),
                      ].map((name) => (
                        <option key={name} value={name}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Custom router identifier
                    <input
                      value={planning.router.model.name}
                      onChange={(e) =>
                        setPlanning({
                          ...planning,
                          router: {
                            ...planning.router!,
                            model: {
                              ...planning.router!.model,
                              name: e.target.value,
                              inference: null,
                            },
                          },
                        })
                      }
                    />
                  </label>
                  <label>
                    Router provider
                    <input
                      value={planning.router.model.provider}
                      onChange={(e) =>
                        setPlanning({
                          ...planning,
                          router: {
                            ...planning.router!,
                            model: {
                              ...planning.router!.model,
                              provider: e.target.value,
                              inference: null,
                            },
                          },
                        })
                      }
                    />
                  </label>
                  <label>
                    Router base URL
                    <input
                      value={planning.router.model.base_url ?? ""}
                      onChange={(e) =>
                        setPlanning({
                          ...planning,
                          router: {
                            ...planning.router!,
                            model: {
                              ...planning.router!.model,
                              base_url: e.target.value || null,
                            },
                          },
                        })
                      }
                    />
                  </label>
                </fieldset>
              )}
              <label>
                Executor reasoning
                <select
                  aria-label="Executor reasoning"
                  value={planning.reasoning_mode}
                  onChange={(e) =>
                    setPlanning({
                      ...planning,
                      reasoning_mode: e.target
                        .value as PlanningSettings["reasoning_mode"],
                    })
                  }
                >
                  {(planning.enabled || planning.router?.enabled) && (
                    <option value="adaptive">
                      Adaptive · reasoning decision
                    </option>
                  )}
                  {!planning.enabled && !planning.router?.enabled && (
                    <option value="configured">
                      Configured executor thinking
                    </option>
                  )}
                  <option value="on">Always ON</option>
                  <option value="off">Always OFF</option>
                </select>
              </label>
              <label>
                Planner model
                <select
                  aria-label="Planner model"
                  value={planning.model.name}
                  onChange={(e) => {
                    const preset = agent.planner_models?.find(
                      (m) =>
                        m.name === e.target.value &&
                        m.provider === planning.model.provider,
                    );
                    setPlanning({
                      ...planning,
                      model: preset
                        ? { ...preset, base_url: planning.model.base_url }
                        : {
                            ...planning.model,
                            name: e.target.value,
                            inference: null,
                          },
                    });
                  }}
                >
                  {[
                    ...new Set([
                      planning.model.name,
                      ...(agent.planner_models ?? [])
                        .filter((m) => m.provider === planning.model.provider)
                        .map((m) => m.name),
                      ...plannerModels,
                    ]),
                  ].map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Planner thinking
                <select
                  aria-label="Planner thinking"
                  value={planning.model.inference?.thinking ?? ""}
                  onChange={(e) =>
                    setPlanning({
                      ...planning,
                      model: {
                        ...planning.model,
                        inference: e.target.value
                          ? { thinking: e.target.value as "on" | "off" }
                          : null,
                      },
                    })
                  }
                >
                  <option value="">Provider default</option>
                  {[
                    ...new Set([
                      ...plannerThinkingModes,
                      ...(planning.model.inference?.thinking
                        ? [planning.model.inference.thinking]
                        : []),
                    ]),
                  ].map((mode) => (
                    <option key={mode} value={mode}>
                      {mode.toUpperCase()}
                    </option>
                  ))}
                </select>
              </label>
              <p
                className="settings-note"
                aria-label="Planner thinking request"
              >
                Planner thinking request:{" "}
                {planning.model.inference?.thinking ?? "provider default"} ·
                independent of executor reasoning.
              </p>
              <label>
                Custom planner identifier
                <input
                  value={planning.model.name}
                  onChange={(e) =>
                    setPlanning({
                      ...planning,
                      model: {
                        ...planning.model,
                        name: e.target.value,
                        inference: null,
                      },
                    })
                  }
                />
              </label>
              <label>
                Planner provider
                <input
                  value={planning.model.provider}
                  onChange={(e) =>
                    setPlanning({
                      ...planning,
                      model: {
                        ...planning.model,
                        provider: e.target.value,
                        inference: null,
                      },
                    })
                  }
                />
              </label>
              <label>
                Planner base URL
                <input
                  value={planning.model.base_url ?? ""}
                  onChange={(e) =>
                    setPlanning({
                      ...planning,
                      model: {
                        ...planning.model,
                        base_url: e.target.value || null,
                      },
                    })
                  }
                />
              </label>
              <p className="settings-note">
                One advisory call per request. User instructions and actual tool
                results take precedence. Planner failure requests ON in Adaptive
                mode; explicit overrides win. No retries or pipelining.
              </p>
            </fieldset>
          )}
          {(!isLocal(draft.provider) ||
            (planning?.reasoning_mode === "adaptive" &&
              planning.router?.enabled &&
              !isLocal(planning.router.model.provider)) ||
            (planning?.enabled && !isLocal(planning.model.provider))) && (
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

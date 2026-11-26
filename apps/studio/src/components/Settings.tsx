import { useEffect, useRef, useState } from "react";
import { X, SlidersHorizontal, ArrowUpRight } from "lucide-react";
import type { Agent, ModelSettings } from "../types";
import { isLocal, validateSettings } from "../state";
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
              "button:not(:disabled), input:not(:disabled)",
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
                  ...draft,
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
          <label>
            Model identifier
            <input
              value={draft.name}
              onChange={(e) => setDraft({ ...draft, name: e.target.value })}
              placeholder="Your loaded model ID"
            />
          </label>
          <label>
            Base URL <span className="optional">optional</span>
            <input
              value={draft.base_url || ""}
              onChange={(e) =>
                setDraft({ ...draft, base_url: e.target.value || null })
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

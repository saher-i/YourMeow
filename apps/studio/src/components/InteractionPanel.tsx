import { useState } from "react";
import type { InteractionView } from "../types";
type Data = Record<string, unknown>;
type Schema = {
  type?: string;
  title?: string;
  description?: string;
  properties?: Record<string, Schema>;
  $ref?: string;
  anyOf?: Schema[];
  default?: unknown;
  minimum?: number;
  enum?: unknown[];
  const?: unknown;
};
function resolve(s: Schema, defs: Record<string, Schema>): Schema {
  if (s.$ref) return resolve(defs[s.$ref.split("/").at(-1)!] ?? {}, defs);
  if (s.anyOf)
    return {
      ...s,
      ...resolve(s.anyOf.find((v) => v.type !== "null") ?? {}, defs),
    };
  return s;
}
function JsonField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: unknown;
  onChange: (v: unknown) => void;
}) {
  const [text, setText] = useState(JSON.stringify(value ?? [], null, 2));
  return (
    <label>
      {label}
      <textarea
        aria-label={label}
        rows={3}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          try {
            const v = JSON.parse(e.target.value);
            e.target.setCustomValidity("");
            onChange(v);
          } catch {
            e.target.setCustomValidity("Enter valid JSON.");
          }
        }}
      />
      <small>Structured JSON. Unknown values should be null.</small>
    </label>
  );
}
function Fields({
  schema,
  defs,
  value,
  onChange,
}: {
  schema: Schema;
  defs: Record<string, Schema>;
  value: Data;
  onChange: (v: Data) => void;
}) {
  return (
    <>
      {Object.entries(schema.properties ?? {}).map(([key, raw]) => {
        const f = resolve(raw, defs),
          label = f.title ?? key.replaceAll("_", " "),
          v = value[key] ?? f.default;
        const set = (next: unknown) => onChange({ ...value, [key]: next });
        if (f.type === "object")
          return (
            <fieldset className="brief-group" key={key}>
              <legend>{label}</legend>
              <Fields
                schema={f}
                defs={defs}
                value={(v ?? {}) as Data}
                onChange={set}
              />
            </fieldset>
          );
        if (f.type === "array")
          return <JsonField key={key} label={label} value={v} onChange={set} />;
        if (f.const !== undefined || f.enum?.length === 1)
          return (
            <p key={key}>
              {label}: {String(f.const ?? f.enum?.[0])}
            </p>
          );
        if (f.type === "boolean")
          return (
            <label className="checkbox-label" key={key}>
              <input
                aria-label={label}
                type="checkbox"
                checked={Boolean(v)}
                onChange={(e) => set(e.target.checked)}
              />
              {label}
            </label>
          );
        return (
          <label key={key}>
            {label}
            <input
              aria-label={label}
              type={
                ["number", "integer"].includes(f.type ?? "") ? "number" : "text"
              }
              min={f.minimum}
              step={f.type === "integer" ? "1" : "any"}
              value={v == null ? "" : String(v)}
              onChange={(e) =>
                set(
                  e.target.value === ""
                    ? null
                    : ["number", "integer"].includes(f.type ?? "")
                      ? Number(e.target.value)
                      : e.target.value,
                )
              }
            />
            {f.description && <small>{f.description}</small>}
          </label>
        );
      })}
    </>
  );
}
export function InteractionPanel({
  view,
  disabled,
  onAction,
}: {
  view: InteractionView;
  disabled: boolean;
  onAction: (action: string, payload?: Data) => void;
}) {
  const initial = Object.keys(view.setup_value ?? {}).length
    ? view.setup_value!
    : (view.setup_example ?? {});
  const [draft, setDraft] = useState<Data>(initial);
  const [format, setFormat] = useState<"form" | "json">(
    view.setup_format ?? "form",
  );
  const [jsonText, setJsonText] = useState(JSON.stringify(initial, null, 2));
  const [jsonError, setJsonError] = useState<string | null>(null);
  const parse = (): Data | null => {
    try {
      const value: unknown = JSON.parse(jsonText);
      if (!value || typeof value !== "object" || Array.isArray(value)) {
        setJsonError("Enter a JSON object, not an array or a single value.");
        return null;
      }
      setJsonError(null);
      return value as Data;
    } catch {
      setJsonError(
        "Enter valid JSON: use double quotes, no comments, and no trailing commas.",
      );
      return null;
    }
  };
  if (
    !view.title &&
    !view.setup_schema &&
    !view.actions?.length &&
    !view.fields &&
    !view.notice &&
    !view.summary
  )
    return null;
  const s = view.setup_schema as
    (Schema & { $defs?: Record<string, Schema> }) | null;
  return (
    <details className="interaction-panel" open={view.expanded}>
      <summary>
        <strong>{view.title ?? "Session state"}</strong>
        <span>{view.status?.replaceAll("_", " ")}</span>
        <small>{view.private_label ?? "Private controls"}</small>
      </summary>
      <p className="settings-note">{view.notice}</p>
      {s && (
        <form
          className="brief-form"
          onSubmit={(e) => {
            e.preventDefault();
            const payload = format === "json" ? parse() : draft;
            if (payload) onAction(view.setup_action ?? "setup", payload);
          }}
        >
          <div className="setup-json-controls">
            <label>
              Setup input
              <select
                aria-label="Setup input format"
                value={format}
                disabled={disabled}
                onChange={(e) => {
                  const next = e.target.value as "form" | "json";
                  if (next === "form") {
                    const value = parse();
                    if (!value) return;
                    setDraft(value);
                  } else setJsonText(JSON.stringify(draft, null, 2));
                  setJsonError(null);
                  setFormat(next);
                }}
              >
                <option value="json">JSON</option>
                <option value="form">Form</option>
              </select>
            </label>
            <small>
              Enter the setup object directly, without a wrapper. Use null for
              unknown values where allowed; 0 is an explicit value. The
              application validates the object when saved.
            </small>
          </div>
          {format === "json" ? (
            <label className="setup-json-editor">
              Setup JSON
              <textarea
                aria-label="Setup JSON"
                rows={18}
                spellCheck={false}
                disabled={disabled}
                value={jsonText}
                onChange={(e) => {
                  setJsonText(e.target.value);
                  setJsonError(null);
                }}
              />
            </label>
          ) : (
            <Fields
              schema={s}
              defs={s.$defs ?? {}}
              value={draft}
              onChange={setDraft}
            />
          )}
          {jsonError && (
            <p className="form-error setup-json-controls" role="alert">
              {jsonError}
            </p>
          )}
          <details className="setup-json-controls">
            <summary>Expected JSON format</summary>
            {view.setup_example && (
              <pre>{JSON.stringify(view.setup_example, null, 2)}</pre>
            )}
            <details>
              <summary>Full validation schema</summary>
              <pre>{JSON.stringify(s, null, 2)}</pre>
            </details>
          </details>
          <button className="primary" disabled={disabled}>
            {view.setup_submit_label ?? "Save setup"}
          </button>
        </form>
      )}
      <div className="interaction-actions">
        {view.actions?.map((a) => (
          <button
            className="text-button"
            key={a.id}
            disabled={disabled}
            onClick={() => {
              if (!a.confirm || window.confirm(a.confirm)) {
                if (a.payload) onAction(a.id, a.payload);
                else onAction(a.id);
              }
            }}
          >
            {a.label}
          </button>
        ))}
      </div>
      {view.summary && (
        <section aria-label={view.summary_title ?? "Summary"}>
          <h3>{view.summary_title ?? "Summary"}</h3>
          <pre>{JSON.stringify(view.summary, null, 2)}</pre>
        </section>
      )}
      {Object.entries(view.fields ?? {}).map(([label, value]) => (
        <details key={label}>
          <summary>{label}</summary>
          <pre>{JSON.stringify(value, null, 2)}</pre>
        </details>
      ))}
      {!!view.records?.length && (
        <details>
          <summary>
            {view.records_title ?? "Records"} · {view.records.length}
          </summary>
          <pre>{JSON.stringify(view.records, null, 2)}</pre>
        </details>
      )}
    </details>
  );
}

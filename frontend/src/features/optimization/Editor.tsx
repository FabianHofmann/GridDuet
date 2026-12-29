import { useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import type { OverrideInfo } from "../../core/generated";
import { act } from "../../core/store";
import { Values } from "./Values";
import { keep, show, useConstraints } from "./drafts";

/** One constraint as YAML. What is typed stays as a draft until it is saved. */
export function Editor(props: { id: string; override: OverrideInfo | null; isBroken: boolean; outcome: string | null }) {
  const { id: key, override, isBroken, outcome } = props;
  const draft = useConstraints((s) => s.drafts[key]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const current = override?.definition ?? null;
  const name = override?.name ?? draft?.name ?? "";
  const text = draft?.text ?? current ?? "";
  const isOutdated = draft !== undefined && override !== null && draft.base !== current;
  const change = (next: { name?: string; text?: string }) =>
    keep(key, { name, text, base: draft ? draft.base : current, ...next });

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    const { open } = useConstraints.getState();
    try {
      const saved = name.trim();
      await callAction("set_override", {
        name: saved,
        definition: text,
        replace: override !== null,
      });
      setError(null);
      keep(key, null);
      // Unless something else was opened meanwhile.
      if (useConstraints.getState().open === open) show({ override: saved });
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : String(problem));
    }
    setBusy(false);
  };
  const discard = () => {
    keep(key, null);
    setError(null);
    if (!override) show("new");
  };

  return (
    <>
      <form className="override" data-agent="set_override" onSubmit={save}>
        {override ? (
          <h2>{override.name}</h2>
        ) : (
          <label>
            Name
            <input
              data-agent="set_override.name"
              required
              readOnly={busy}
              pattern="[A-Za-z_][A-Za-z0-9_]*"
              title="Letters, digits and _"
              value={name}
              onChange={(e) => change({ name: e.target.value })}
            />
          </label>
        )}
        <textarea
          data-agent="set_override.definition"
          aria-label="Definition"
          spellCheck={false}
          readOnly={busy}
          rows={Math.min(24, Math.max(10, text.split("\n").length + 1))}
          value={text}
          onChange={(e) => change({ text: e.target.value })}
        />
        {error && (
          <p className="problem" role="alert">
            {error}
          </p>
        )}
        {isOutdated && (
          <p className="warning" role="status">
            This has changed meanwhile. <b>Discard changes</b> shows the new version, and <b>Save</b>{" "}
            replaces it.
          </p>
        )}
        <div className="actions">
          <button className="primary" disabled={busy || (override !== null && !draft && !isBroken)}>
            {override ? "Save" : "Add"}
          </button>
          {draft && (
            <button data-agent="step" type="button" onClick={discard}>
              Discard changes
            </button>
          )}
          <span className="spacer" />
          {override && (
            <button
              data-agent="remove_override"
              type="button"
              onClick={async () => {
                if (!(await act("remove_override", { name: override.name }))) return;
                keep(key, null);
                show("new");
              }}
            >
              Remove
            </button>
          )}
        </div>
      </form>
      {override && override.findings.length > 0 && (
        <p className="warning" role="note">
          {override.findings.join(" ")}
        </p>
      )}
      {outcome && <p className="outcome">{outcome}.</p>}
      {override && (
        <ul className="effects">
          {override.effects.map(({ kind, key, effect }) => (
            <li key={`${kind} ${key}`}>
              <span className="muted">
                {effect} the {WORDS[kind] ?? kind}
              </span>{" "}
              <code>{key}</code>
            </li>
          ))}
        </ul>
      )}
      {override?.parameters.map((parameter) => (
        <Values key={parameter.name} override={override.name} parameter={parameter} />
      ))}
    </>
  );
}

const WORDS: Partial<Record<OverrideInfo["effects"][number]["kind"], string>> = {
  constraints: "constraint",
  variables: "variable",
  expressions: "expression",
  parameters: "parameter",
  conditions: "condition",
  mappings: "mapping",
  dimensions: "dimension",
};

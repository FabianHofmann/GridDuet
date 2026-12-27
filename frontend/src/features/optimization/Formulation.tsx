import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import type { Formulation as Found, FormulationEntry } from "../../core/generated";
import { act, showError } from "../../core/store";
import { show, startNew, toChange, toRemove, useConstraints, type Kind } from "./drafts";

const LIMIT = 50;
const KINDS: Record<Kind, string> = {
  constraints: "Constraints",
  objective: "Objective",
  variables: "Variables",
  expressions: "Expressions",
  parameters: "Parameters",
  conditions: "Conditions",
  mappings: "Mappings",
  dimensions: "Dimensions",
  piecewise: "Piecewise curves",
  assumptions: "Assumptions",
  macros: "Macros",
};
const CHANGEABLE: Kind[] = ["constraints", "objective", "variables", "expressions"];

/** All that PyPSA optimizes, to look up names or to change it. */
export function Formulation({ version }: { version: string }) {
  const { search, kind } = useConstraints();
  const [found, setFound] = useState<Found | null>(null);
  useEffect(() => {
    let isCurrent = true;
    // Not for each letter.
    const timer = setTimeout(() => {
      callAction("get_formulation", { search, kind, limit: LIMIT }).then(
        (next) => isCurrent && setFound(next),
        (error) => isCurrent && showError(error),
      );
    }, 200);
    return () => {
      isCurrent = false;
      clearTimeout(timer);
    };
  }, [search, kind, version]);

  return (
    <div className="formulation">
      <h2>Formulation</h2>
      <p className="muted">
        What PyPSA optimizes, with your own constraints. Use these names in a constraint.
      </p>
      <div className="formulation-search">
        <input
          data-agent="show_optimization.search"
          type="search"
          aria-label="Search the formulation"
          placeholder="Search, such as ramp or generators_p"
          value={search}
          onChange={(e) => useConstraints.setState({ search: e.target.value })}
        />
        <select
          data-agent="show_optimization.kind"
          aria-label="Kind"
          value={kind ?? ""}
          onChange={(e) => useConstraints.setState({ kind: (e.target.value || null) as Kind | null })}
        >
          <option value="">Everything</option>
          {Object.entries(KINDS).map(([value, title]) => (
            <option key={value} value={value}>
              {title}
            </option>
          ))}
        </select>
      </div>
      {!found && <p className="muted">Reading the formulation…</p>}
      <ul>
        {found?.entries.map((entry) => <Row key={`${entry.kind} ${entry.key}`} entry={entry} />)}
      </ul>
      {found?.total === 0 && <p className="muted">Nothing has these words.</p>}
      {found && found.total > found.entries.length && (
        <p className="muted">and {found.total - found.entries.length} more. Search to find them.</p>
      )}
    </div>
  );
}

function Row({ entry }: { entry: FormulationEntry }) {
  const { kind, key, description, definition, origin, source } = entry;
  const switchOff = async () => {
    const name = `no_${key}`;
    if (await act("set_override", { name, definition: toRemove(entry) })) show({ override: name });
  };
  return (
    <li aria-label={key}>
      <div className="formulation-head">
        <code>{key}</code>
        {origin === "composite" && <small>from the composite type {source}</small>}
        <span className="spacer" />
        {origin === "override" && source && (
          <button
            data-agent="show_optimization.override"
            className="quiet"
            onClick={() => show({ override: source })}
          >
            Open {source}
          </button>
        )}
        {origin === "pypsa" && CHANGEABLE.includes(kind) && (
          <button
            data-agent="set_override"
            className="quiet"
            onClick={() => startNew(`own_${key}`, toChange(entry))}
          >
            Change
          </button>
        )}
        {origin === "pypsa" && kind === "constraints" && (
          <button data-agent="set_override" className="quiet" onClick={() => void switchOff()}>
            Switch off
          </button>
        )}
      </div>
      {description && <p>{description}</p>}
      <pre>{definition}</pre>
    </li>
  );
}

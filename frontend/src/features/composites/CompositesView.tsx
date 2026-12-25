import { Boxes, Pencil, Plus } from "lucide-react";
import { useState } from "react";
import { edit, selectGroup, useGroups } from "../../core/groups";
import type { CompositeTypeInfo } from "../../core/generated";
import { useStore } from "../../core/store";
import { Diagram } from "./Diagram";
import "./composites.css";

/** A table shows this many composites at a time. */
const PAGE = 100;

/** Each type of composite: its parts, what ties them, and its composites side by side. */
export default function CompositesView() {
  const groups = useGroups();
  if (!groups) return null;
  const types = groups.composite_types;
  return (
    <section className="view composites" aria-label="Composites">
      <header>
        <p className="muted">
          A composite is a technology of several components, with the constraints that tie them.
        </p>
        <button data-agent="define_composite" onClick={() => edit({ kind: "type" })}>
          <Plus /> New type
        </button>
      </header>
      {types.length === 0 && <p className="muted">This network has none yet. Define a type to start, such as a battery.</p>}
      {types.map((type) => (
        <Type key={type.name} type={type} />
      ))}
    </section>
  );
}

function Type({ type }: { type: CompositeTypeInfo }) {
  return (
    <article aria-label={type.name}>
      <header>
        <h2>
          <Boxes /> {type.name}
        </h2>
        <button data-agent="define_composite" className="quiet" onClick={() => edit({ kind: "type", name: type.name })}>
          <Pencil /> Edit type
        </button>
        <button data-agent="edit_composite" onClick={() => edit({ kind: "composite", type: type.name })}>
          <Plus /> Add
        </button>
      </header>
      {type.description && <p>{type.description}</p>}
      {type.problem && <p className="warning">{type.problem}</p>}
      <Diagram type={type} />
      {type.math.length > 0 && (
        <ul className="rules" aria-label={`Math of ${type.name}`}>
          {type.math.map(({ name, kind, description, expression }) => (
            <li key={name}>
              <small>{kind}</small>
              <span title={name}>{description || name}</span>
              {expression && <code>{expression}</code>}
            </li>
          ))}
        </ul>
      )}
      <Composites type={type} />
    </article>
  );
}

function Composites({ type }: { type: CompositeTypeInfo }) {
  const chosen = useStore((s) => s.session!.selected_group);
  const [limit, setLimit] = useState(PAGE);
  const { composites, parameters } = type;
  if (composites.length === 0) return <p className="muted">There is no {type.name} in the network yet.</p>;
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>name</th>
            {parameters.map(({ name, kind }) => (
              <th key={name} className={isNumber(kind) ? "number" : undefined}>
                {name}
              </th>
            ))}
            <th />
          </tr>
        </thead>
        <tbody>
          {composites.slice(0, limit).map(({ name, values, series, members }) => (
            <tr key={name} aria-selected={chosen?.group === "composite" && chosen.label === name}>
              <td>
                <button
                  data-agent="select_group"
                  className="link"
                  title={`Select its ${members.length} parts`}
                  onClick={(e) => selectGroup("composite", name, e.ctrlKey || e.metaKey)}
                >
                  {name}
                </button>
              </td>
              {parameters.map((parameter) => {
                const value = values[parameter.name];
                return (
                  <td
                    key={parameter.name}
                    className={isNumber(parameter.kind) ? "number" : undefined}
                    data-usual={value === parameter.default}
                  >
                    {series.includes(parameter.name) ? "∿ over time" : typeof value === "number" ? value.toLocaleString("en", { maximumSignificantDigits: 6 }) : String(value ?? "")}
                  </td>
                );
              })}
              <td>
                <button
                  data-agent="edit_composite"
                  className="quiet icon"
                  title={`Edit ${name}`}
                  aria-label={`Edit ${name}`}
                  onClick={() => edit({ kind: "composite", type: type.name, name })}
                >
                  <Pencil />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {composites.length > limit && (
        <button data-agent="page" className="quiet" onClick={() => setLimit(limit + 4 * PAGE)}>
          Show more of {composites.length.toLocaleString()}
        </button>
      )}
    </div>
  );
}

const isNumber = (kind: string) => kind === "number" || kind === "integer";

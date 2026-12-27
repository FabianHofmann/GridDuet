import { useMemo, useState } from "react";
import { CATALOGUE } from "../../core/catalogue";
import type { OwnParameter } from "../../core/generated";
import { act, useStore } from "../../core/store";

/** More rows need the filter. */
const MOST_ROWS = 100;

/** The numbers that a constraint reads from the components, one for each. */
export function Values({ override, parameter }: { override: string; parameter: OwnParameter }) {
  const { name, type, description, needs_all, values } = parameter;
  const items = useStore((s) => s.items);
  const [query, setQuery] = useState("");
  const names = useMemo(
    () => items.filter((item) => item.type === type).map((item) => item.name),
    [items, type],
  );
  const found = names.filter((n) => n.toLowerCase().includes(query.toLowerCase()));
  const missing = names.filter((n) => values[n] === undefined).length;
  return (
    <section className="own-values" aria-label={name}>
      <h3>
        <code>{name}</code>
      </h3>
      <p className={needs_all && missing > 0 ? "warning" : "muted"}>
        {description && `${description}. `}
        {needs_all && missing > 0
          ? `Each needs a value, and ${missing} have none.`
          : !needs_all && "Without a value, the constraint leaves a component out."}
      </p>
      {names.length > 10 && (
        <input
          data-agent="step"
          type="search"
          aria-label="Find a component"
          placeholder={`Find in ${names.length} ${CATALOGUE[type].plural.replaceAll("_", " ")}`}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      )}
      <table>
        <tbody>
          {found.slice(0, MOST_ROWS).map((component) => (
            <tr key={component}>
              <td>{component}</td>
              <td>
                <Field override={override} parameter={parameter} component={component} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {found.length > MOST_ROWS && (
        <p className="muted">and {found.length - MOST_ROWS} more. Use the field above to find them.</p>
      )}
    </section>
  );
}

function Field(props: { override: string; parameter: OwnParameter; component: string }) {
  const { override, parameter, component } = props;
  const { name, kind, values } = parameter;
  const known = values[component];
  const save = (value: string | number | boolean | null) =>
    act("set_override", { name: override, values: { [name]: { [component]: value } } });
  if (kind === "boolean")
    return (
      <input
        data-agent="set_override.values"
        type="checkbox"
        aria-label={component}
        checked={known === true}
        onChange={(e) => void save(e.target.checked)}
      />
    );
  // A field for numbers cannot show the infinite ones that a file may have.
  const infinite = known === "inf" ? "∞" : known === "-inf" ? "-∞" : null;
  const before = known === undefined || (kind !== "text" && infinite) ? "" : String(known);
  return (
    <input
      // It starts again with each new value, also if the agent sets it.
      key={String(known)}
      data-agent="set_override.values"
      aria-label={component}
      type={kind === "text" ? "text" : "number"}
      step={kind === "integer" ? 1 : "any"}
      placeholder={infinite ?? "none"}
      defaultValue={before}
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
        if (e.key === "Escape") e.currentTarget.value = before;
      }}
      onBlur={async ({ currentTarget: field }) => {
        const typed = field.value.trim();
        if (typed === before || field.validity.badInput) return;
        const value = typed === "" ? null : kind === "text" ? typed : Number(typed);
        if (!(await save(value))) field.value = before;
      }}
    />
  );
}

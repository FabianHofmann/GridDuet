import { useMemo, useState, type FormEvent } from "react";
import type { CompositeTypeInfo, Parameter } from "../../core/generated";
import { act, useStore } from "../../core/store";
import { Outdated } from "./Outdated";
import { selectGroup } from "./groups";

const EXAMPLE = `name: battery
description: a battery whose charger and discharger share one inverter
parameters:
  bus: null
  efficiency: 0.95
  max_hours: 8
  capital_cost_power: 0
  capital_cost_energy: 0
components:
  Bus:
    dc: {carrier: battery}
  Link:
    charger: {bus0: $bus, bus1: "@dc", carrier: battery, efficiency: $efficiency,
              p_nom_extendable: true, capital_cost: $capital_cost_power}
    discharger: {bus0: "@dc", bus1: $bus, carrier: battery, efficiency: $efficiency,
                 p_nom_extendable: true}
  Store:
    store: {bus: "@dc", carrier: battery, e_nom_extendable: true, e_cyclic: true,
            capital_cost: $capital_cost_energy}
math:
  constraints:
    battery_inverter:
      description: the charger and the discharger share one rating
      dims: [scenario, battery]
      expression: >-
        at(links_p_nom_effective, by=battery[charger])
        == at(links_p_nom_effective, by=battery[discharger])
    battery_duration:
      description: the store holds at most max_hours of discharge
      dims: [scenario, battery]
      expression: >-
        at(stores_e_nom_effective, by=battery[store])
        <= battery_max_hours * at(links_p_nom_effective, by=battery[discharger])
`;

/** Defines a type of composite as YAML, starting from an example. */
export function TypeForm({ type, close }: { type: CompositeTypeInfo | undefined; close: () => void }) {
  const [before] = useState(type?.definition);
  const isOutdated = type !== undefined && type.definition !== before;
  const [definition, setDefinition] = useState(type?.definition ?? EXAMPLE);
  const run = async (done: Promise<boolean>) => {
    if (await done) close();
  };
  return (
    <form
      data-agent="define_composite"
      onSubmit={(event) => {
        event.preventDefault();
        void run(act("define_composite", { definition, replace: type !== undefined }));
      }}
    >
      <h2>{type ? `Composite type ${type.name}` : "New composite type"}</h2>
      <p className="muted">
        A technology that consists of several components, with the constraints that tie them.{" "}
        <code>$bus</code> is a parameter, <code>@dc</code> another part.
      </p>
      <textarea
        data-agent="define_composite.definition"
        aria-label="Definition"
        spellCheck={false}
        value={definition}
        onChange={(e) => setDefinition(e.target.value)}
      />
      {isOutdated && <Outdated />}
      <div className="actions">
        <button className="primary" disabled={isOutdated}>{type ? "Apply" : "Define"}</button>
        <button data-agent="step" type="button" onClick={close}>
          Cancel
        </button>
        <span className="spacer" />
        {type && (
          <button
            data-agent="remove_group"
            type="button"
            disabled={type.composites.length > 0}
            title={type.composites.length > 0 ? "Delete its composites first" : undefined}
            onClick={() => void run(act("remove_group", { name: type.name }))}
          >
            Remove the type
          </button>
        )}
      </div>
    </form>
  );
}

/** The parameters of a composite, or of a new one. */
export function CompositeForm(props: { type: CompositeTypeInfo; name: string | undefined; close: () => void }) {
  const { type, close } = props;
  const composite = type.composites.find(({ name }) => name === props.name);
  const [name, setName] = useState(composite?.name ?? "");
  const [values, setValues] = useState<Record<string, string | boolean>>({});
  const items = useStore((s) => s.items);
  const buses = useMemo(() => items.filter((item) => item.type === "Bus"), [items]);
  const isTaken = !composite && type.composites.some((other) => other.name === name.trim());

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!(await act("edit_composite", { type: type.name, name: name.trim(), values }))) return;
    selectGroup("composite", name.trim());
    close();
  };
  const field = ({ name, kind, default: usual, required }: Parameter) => {
    const value = values[name] ?? composite?.values[name] ?? usual ?? "";
    const change = (next: string | boolean) => setValues({ ...values, [name]: next });
    return (
      <label key={name}>
        {kind !== "boolean" && name}
        {kind === "bus" ? (
          <select
            data-agent="edit_composite.values"
            aria-label={name}
            required
            value={String(value)}
            onChange={(e) => change(e.target.value)}
          >
            <option value="">Choose a bus</option>
            {buses.map((bus) => (
              <option key={bus.name}>{bus.name}</option>
            ))}
          </select>
        ) : kind === "boolean" ? (
          <input
            data-agent="edit_composite.values"
            aria-label={name}
            type="checkbox"
            checked={value === true}
            onChange={(e) => change(e.target.checked)}
          />
        ) : (
          <input
            data-agent="edit_composite.values"
            aria-label={name}
            required={required}
            value={String(value)}
            onChange={(e) => change(e.target.value)}
          />
        )}
        {kind === "boolean" && name}
      </label>
    );
  };
  return (
    <form data-agent="edit_composite" onSubmit={save}>
      <h2>{composite ? composite.name : `New ${type.name}`}</h2>
      {type.description && <p className="muted">{type.description}</p>}
      {!composite && (
        <label>
          name
          <input
            data-agent="edit_composite.name"
            required
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
      )}
      {isTaken && <p className="warning">There is a {type.name} with this name.</p>}
      {type.parameters.map(field)}
      <div className="actions">
        <button className="primary" disabled={isTaken}>
          {composite ? "Apply" : "Create"}
        </button>
        <button data-agent="step" type="button" onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}

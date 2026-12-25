import { useMemo, useState, type FormEvent } from "react";
import type { CompositeTypeInfo, Parameter } from "../../core/generated";
import { editedScenario } from "../../core/parts";
import { act, useStore } from "../../core/store";
import { Outdated } from "../../ui/Outdated";
import { selectGroup } from "../../core/groups";

/** Defines a type of composite as YAML, starting from an example. */
export function TypeForm(props: {
  type: CompositeTypeInfo | undefined;
  /** What a new type starts from. */
  example: string;
  close: () => void;
}) {
  const { type, example, close } = props;
  const [before] = useState(type?.definition);
  const isOutdated = type !== undefined && type.definition !== before;
  const [definition, setDefinition] = useState(type?.definition ?? example);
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
            disabled={type.total > 0}
            title={type.total > 0 ? "Delete its composites first" : undefined}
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
export function CompositeForm(props: {
  type: CompositeTypeInfo;
  name: string | undefined;
  /** Beside the network instead of in a dialog. */
  isInline?: boolean;
  /** After a change, or without one. */
  close: () => void;
}) {
  const { type, isInline = false, close } = props;
  const composite = type.composites.find(({ name }) => name === props.name);
  const [name, setName] = useState(composite?.name ?? "");
  const [values, setValues] = useState<Record<string, string | boolean>>({});
  const items = useStore((s) => s.items);
  const buses = useMemo(() => items.filter((item) => item.type === "Bus"), [items]);
  const isTaken = !composite && type.composites.some((other) => other.name === name.trim());

  const isChanged = Object.keys(values).length > 0;

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!(await act("edit_composite", { type: type.name, name: name.trim(), values, scenario: composite ? editedScenario() : null }))) return;
    if (!isInline) selectGroup("composite", name.trim());
    close();
  };
  const field = ({ name, kind, default: usual, required }: Parameter) => {
    const isSeries = composite?.series.includes(name) ?? false;
    const value = values[name] ?? (isSeries ? "" : (composite?.values[name] ?? usual ?? ""));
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
            required={required && !isSeries}
            placeholder={isSeries ? "Over time" : undefined}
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
      {!isInline && <h2>{composite ? composite.name : `New ${type.name}`}</h2>}
      {!isInline && type.description && <p className="muted">{type.description}</p>}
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
        <button className="primary" disabled={isTaken || (isInline && !isChanged)}>
          {composite ? "Apply" : "Create"}
        </button>
        <button data-agent="step" type="button" disabled={isInline && !isChanged} onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}

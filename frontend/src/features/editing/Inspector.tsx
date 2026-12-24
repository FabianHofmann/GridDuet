import { MousePointerClick } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import { act, loadSchema, select, showError, useStore } from "../../core/store";
import { CATALOGUE, isAttached, isBranch, isBusAttribute } from "../../core/catalogue";
import type { Attribute, ComponentType, Item, Ref } from "../../core/generated";
import { TypeDot } from "../../ui/TypeDot";
import "./editing.css";

type Value = Attribute["default"];

export function Inspector() {
  const draft = useStore((s) => s.draft);
  const selection = useStore((s) => s.session!.selection);
  const only = selection.length === 1 ? selection[0] : undefined;

  if (draft) return <Editor key={`new ${draft}`} type={draft} />;
  if (only) return <Editor key={`${only.type} ${only.name}`} type={only.type} name={only.name} />;
  return (
    <aside aria-label="Inspector">
      {selection.length === 0 ? (
        <div className="empty muted">
          <MousePointerClick />
          <p>Select a component to edit it. Hold Ctrl or ⌘ to select several.</p>
        </div>
      ) : (
        <>
          <h2>{selection.length} selected</h2>
          <ul className="selected">
            {selection.map((ref) => (
              <li key={ref.type + ref.name}>
                <button title={`Select only ${ref.type} ${ref.name}`} onClick={() => select([ref])}>
                  <TypeDot type={ref.type} symbol /> {ref.name}
                </button>
              </li>
            ))}
          </ul>
          <DeleteButton components={selection} />
        </>
      )}
    </aside>
  );
}

function DeleteButton({ components }: { components: Ref[] }) {
  return (
    <button type="button" onClick={() => act("delete_components", { components })}>
      Delete …
    </button>
  );
}

function Editor({ type, name }: { type: ComponentType; name?: string }) {
  const schema = useStore((s) => s.schemas[type]);
  const stateId = useStore((s) => s.session!.state_id);
  const selection = useStore((s) => s.session!.selection);
  const items = useStore((s) => s.items);
  const buses = useMemo(() => items.filter((i) => i.type === "Bus"), [items]);
  const [item, setItem] = useState<Item | null>(null);
  const [edits, setEdits] = useState<Record<string, string | boolean>>(() =>
    name === undefined ? defaultBuses(type, selection) : {},
  );

  useEffect(() => void loadSchema(type), [type, stateId]);
  useEffect(() => {
    if (name === undefined) return;
    let current = true;
    callAction("get_components", { type, names: [name], include_series: true })
      .then(({ items }) => current && setItem(items[0] ?? null))
      .catch(showError);
    return () => {
      current = false;
    };
  }, [type, name, stateId]);

  if (!schema || (name !== undefined && !item)) return <aside aria-label="Inspector" />;

  const edit = (attribute: string, value: string | boolean) =>
    setEdits((all) => ({ ...all, [attribute]: value }));

  const field = (attribute: Attribute) => {
    const id = `field-${attribute.name}`;
    const stored =
      item?.series?.[attribute.name]?.join(", ") ??
      item?.values[attribute.name] ??
      (attribute.name === "name" ? name : undefined) ??
      attribute.default ??
      "";
    const value = edits[attribute.name] ?? stored;
    const isBus = isBusAttribute(attribute.name);
    return (
      <div className="field" key={attribute.name} title={attribute.description}>
        <label htmlFor={id}>
          {attribute.name}
          {attribute.unit && <small> {attribute.unit}</small>}
          {attribute.time_series && (
            <small className="series" role="img" aria-label="or a time series">
              {" "}
              ∿
            </small>
          )}
        </label>
        {attribute.kind === "boolean" ? (
          <input
            id={id}
            type="checkbox"
            checked={value === true}
            onChange={(e) => edit(attribute.name, e.target.checked)}
          />
        ) : isBus ? (
          <select
            id={id}
            required={attribute.required}
            value={String(value)}
            onChange={(e) => edit(attribute.name, e.target.value)}
          >
            <option value="">{attribute.required ? "Choose a bus" : "No bus"}</option>
            {buses.map((bus) => (
              <option key={bus.name}>{bus.name}</option>
            ))}
          </select>
        ) : (
          <input
            id={id}
            required={attribute.required}
            value={String(value)}
            onChange={(e) => edit(attribute.name, e.target.value)}
          />
        )}
      </div>
    );
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const { name: newName, ...rest } = edits;
    const values = Object.fromEntries(
      Object.entries(rest).map(([key, value]) => [
        key,
        parse(value, schema.find((a) => a.name === key)!),
      ]),
    );
    if (name !== undefined) {
      const component = { type, name, values, ...(newName ? { new_name: String(newName) } : {}) };
      if (await act("update_components", { components: [component] })) setEdits({});
      return;
    }
    const component = { type, name: String(newName ?? ""), values };
    if (await act("create_components", { components: [component] })) {
      useStore.setState({ draft: null });
      void act("select", { components: [{ type, name: component.name }] });
    }
  };

  const main = ["name", ...CATALOGUE[type].main_attributes];
  const others = schema.filter((a) => !main.includes(a.name));
  const changed = Object.keys(edits).length > 0;
  return (
    <aside aria-label="Inspector">
      <h2>{name === undefined ? `New ${type}` : `${type} ${name}`}</h2>
      <form onSubmit={save}>
        {main.flatMap((key) => schema.filter((a) => a.name === key).map(field))}
        <details>
          <summary>{others.length} more attributes</summary>
          {others.map(field)}
        </details>
        <p className="hint muted">
          <span className="series">∿</span> takes one value, or a list with one value per
          snapshot, such as 1, 2, 3.
        </p>
        <div className="actions">
          <button className="primary" disabled={!changed}>
            {name === undefined ? "Create" : "Apply"}
          </button>
          <button
            type="button"
            disabled={!changed && name !== undefined}
            onClick={() => {
              setEdits({});
              useStore.setState({ draft: null });
            }}
          >
            Cancel
          </button>
          {name !== undefined && <DeleteButton components={[{ type, name }]} />}
        </div>
      </form>
    </aside>
  );
}

function defaultBuses(type: ComponentType, selection: Ref[]): Record<string, string> {
  const [first, second] = selection.filter((ref) => ref.type === "Bus").map((ref) => ref.name);
  if (!first) return {};
  if (isAttached(type)) return { bus: first };
  if (!isBranch(type)) return {};
  return second ? { bus0: first, bus1: second } : { bus0: first };
}

function parse(value: string | boolean, attribute: Attribute): Value | Value[] {
  if (typeof value === "boolean" || attribute.kind === "text") return value;
  const one = (text: string): Value => {
    const trimmed = text.trim();
    if (trimmed === "") return null;
    const number = Number(trimmed);
    return Number.isFinite(number) ? number : trimmed;
  };
  return attribute.time_series && value.includes(",") ? value.split(",").map(one) : one(value);
}

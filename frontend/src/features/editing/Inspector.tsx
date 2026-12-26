import { MousePointerClick } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import { act, inputsVersion, loadSchema, select, showError, useStore } from "../../core/store";
import { editedScenario } from "../../core/parts";
import { CATALOGUE, isBranch, isBusAttribute } from "../../core/catalogue";
import {
  editDraft,
  endDraft,
  needsBuses,
  suggestName,
  takenNames,
  type Draft,
} from "../../core/draft";
import { useFocusRequest } from "../../core/opened";
import type { Attribute, ComponentType, Item, Ref } from "../../core/generated";
import { useShortcut } from "../../ui/shortcuts";
import { TypeDot } from "../../ui/TypeDot";
import { toValue, valueOf } from "./cells";
import { openSeries } from "./series";
import { extensions } from "./extend";
import "./editing.css";

type Value = Attribute["default"];

/** Its first field, if it has one now. */
function focusField(): boolean {
  const field = document.querySelector<HTMLElement>(
    "aside :is(input, select, textarea):enabled",
  );
  field?.focus();
  return field !== null;
}

export function Inspector({ visible }: { visible: boolean }) {
  const draft = useStore((s) => s.draft);
  const selection = useStore((s) => s.session!.selection);
  const scenario = useStore((s) => s.session!.parts.scenario);
  const isComposite = useStore((s) => s.session!.selected_group?.group === "composite");
  const only = selection.length === 1 ? selection[0] : undefined;
  // data-agent: step delete_components
  useShortcut(({ key }) => {
    if (key === "Escape" && draft) endDraft();
    if (key === "Delete" && !draft && selection.length > 0)
      void act("delete_components", { components: selection });
  });

  useFocusRequest("inspector", focusField, visible);

  if (draft) return <Editor key={`new ${draft.type}`} type={draft.type} draft={draft} />;
  // What is typed belongs to one scenario.
  if (only)
    return <Editor key={`${scenario} ${only.type} ${only.name}`} type={only.type} name={only.name} />;
  return (
    <aside aria-label="Inspector">
      {selection.length === 0 ? (
        <div className="empty muted">
          <MousePointerClick />
          <p>Select a component to edit it. Hold Ctrl or ⌘ to select several.</p>
        </div>
      ) : (
        <>
          {isComposite ? (
            // Its parameters above say most of what there is to know.
            <details className="parts">
              <summary data-agent="page">{selection.length} parts</summary>
              <Selected />
            </details>
          ) : (
            <>
              <h2>{selection.length} selected</h2>
              <Extend />
              <Selected />
            </>
          )}
          <DeleteButton components={selection} />
        </>
      )}
    </aside>
  );
}

function Selected() {
  const selection = useStore((s) => s.session!.selection);
  return (
    <ul className="selected">
      {selection.map((ref) => (
        <li key={ref.type + ref.name}>
          <button data-agent="select" title={`Select only ${ref.type} ${ref.name}`} onClick={() => select([ref])}>
            <TypeDot type={ref.type} symbol /> {ref.name}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Let the selection grow to a whole group. */
function Extend() {
  const items = useStore((s) => s.items);
  const selection = useStore((s) => s.session!.selection);
  const found = useMemo(() => extensions(items, selection), [items, selection]);
  if (found.length === 0) return null;
  return (
    <div className="extend" role="group" aria-label="Select more">
      {found.map(({ label, items }) => (
        <button data-agent="select" key={label} type="button" onClick={() => select(items)}>
          {label} <small>{items.length.toLocaleString()}</small>
        </button>
      ))}
    </div>
  );
}

function DeleteButton({ components }: { components: Ref[] }) {
  return (
    <button data-agent="delete_components" type="button" onClick={() => act("delete_components", { components })}>
      Delete …
    </button>
  );
}

/** What a click in the views does for a new component. */
function hintFor(type: ComponentType): string | null {
  if (type === "Bus") return "Click on the map to place it.";
  if (!needsBuses(type)) return null;
  return isBranch(type)
    ? "Click the two buses on the map or in the schematic."
    : "Click its bus on the map or in the schematic.";
}

/** Shows an existing component by its name, or a new one with a draft. */
function Editor({ type, name, draft }: { type: ComponentType; name?: string; draft?: Draft }) {
  const schema = useStore((s) => s.schemas[type]);
  const version = useStore((s) => inputsVersion(s.session!));
  const items = useStore((s) => s.items);
  const buses = useMemo(() => items.filter((i) => i.type === "Bus"), [items]);
  const [item, setItem] = useState<Item | null>(null);
  const [changes, setEdits] = useState<Draft["values"]>({});
  const edits = draft?.values ?? changes;
  const suggestion = useMemo(
    () => (draft ? suggestName(draft, takenNames(items)) : ""),
    [draft, items],
  );

  useEffect(() => void loadSchema(type), [type, version]);
  useEffect(() => {
    if (name === undefined) return;
    let current = true;
    callAction("get_components", { type, names: [name] })
      .then(({ items }) => current && setItem(items[0] ?? null))
      .catch(showError);
    return () => {
      current = false;
    };
  }, [type, name, version]);

  if (!schema || (name !== undefined && !item)) return <aside aria-label="Inspector" />;

  const edit = (attribute: string, value: string | boolean) =>
    draft
      ? editDraft({ [attribute]: value })
      : setEdits((all) => ({ ...all, [attribute]: value }));

  const field = (attribute: Attribute) => {
    const id = `field-${attribute.name}`;
    const stored =
      (item ? valueOf(item, attribute) : undefined) ??
      (attribute.name === "name" ? (name ?? suggestion) : undefined) ??
      attribute.default ??
      "";
    const value = edits[attribute.name] ?? stored;
    const isBus = isBusAttribute(attribute.name);
    const isSeries = item?.series_attributes?.includes(attribute.name);
    return (
      <div className="field" key={attribute.name} title={attribute.description}>
        <div>
          <label htmlFor={id}>
            {attribute.name}
            {attribute.unit && <small> {attribute.unit}</small>}
          </label>
          {attribute.time_series && name !== undefined && !isSeries && (
            <button
              data-agent="show_time_series"
              type="button"
              className="link series"
              aria-label={`Edit ${attribute.name} over time`}
              title="Edit over time"
              onClick={() => openSeries({ type, name, attribute: attribute.name })}
            >
              ∿
            </button>
          )}
        </div>
        {isSeries && name !== undefined ? (
          <button
            data-agent="show_time_series"
            id={id}
            type="button"
            aria-label={`${attribute.name} over time`}
            onClick={() => openSeries({ type, name, attribute: attribute.name })}
          >
            <span className="series">∿</span> Over time
          </button>
        ) : attribute.kind === "boolean" ? (
          <input
            data-agent="step"
            id={id}
            type="checkbox"
            checked={value === true}
            onChange={(e) => edit(attribute.name, e.target.checked)}
          />
        ) : isBus ? (
          <select
            data-agent="step"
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
            data-agent="step"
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
      if (await act("update_components", { scenario: editedScenario(), components: [component] })) setEdits({});
      return;
    }
    const component = { type, name: String(newName ?? suggestion), values };
    if (await act("create_components", { components: [component] })) {
      endDraft();
      void act("select", { components: [{ type, name: component.name }] });
    }
  };

  const main = ["name", ...CATALOGUE[type].main_attributes];
  const others = schema.filter((a) => !main.includes(a.name));
  const changed = Object.keys(edits).length > 0;
  return (
    <aside aria-label="Inspector">
      <h2>{name === undefined ? `New ${type}` : `${type} ${name}`}</h2>
      {!draft && <Extend />}
      {draft && hintFor(type) && <p className="hint">{hintFor(type)}</p>}
      <form data-agent="create_components update_components" onSubmit={save}>
        {main.flatMap((key) => schema.filter((a) => a.name === key).map(field))}
        <details>
          <summary>{others.length} more attributes</summary>
          {others.map(field)}
        </details>
        <div className="actions">
          <button className="primary" disabled={!changed && !draft}>
            {name === undefined ? "Create" : "Apply"}
          </button>
          <button
            data-agent="step"
            type="button"
            disabled={!changed && name !== undefined}
            onClick={() => {
              setEdits({});
              endDraft();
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

const parse = (value: string | boolean, attribute: Attribute): Value =>
  typeof value === "boolean" ? value : (toValue(value, attribute) ?? null);

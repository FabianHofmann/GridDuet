import { MousePointerClick, Table2, Tag, X } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { callAction } from "../../core/api";
import { onlyGroup, selectGroup } from "../../core/groups";
import { act, choose, deleteSelected, inputsVersion, loadSchema, select, showError, useStore } from "../../core/store";
import { editedScenario } from "../../core/parts";
import { CATALOGUE, isBranch, isBusAttribute } from "../../core/catalogue";
import {
  INSPECTOR,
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

/** Put the cursor into the first field, or on the tab if there is none. */
function focusField(): boolean {
  const field =
    document.querySelector<HTMLElement>("aside :is(input, select, textarea):enabled") ??
    document.querySelector<HTMLElement>(".right [role=tab][data-open=true]");
  field?.focus();
  return true;
}

export function Inspector({ visible }: { visible: boolean }) {
  const draft = useStore((s) => s.draft);
  const selection = useStore((s) => s.session!.selection);
  const scenario = useStore((s) => s.session!.parts.scenario);
  const isComposite = useStore((s) => onlyGroup(s.session!)?.group === "composite");
  const only = selection.length === 1 ? selection[0] : undefined;
  // data-agent: step select delete_components
  useShortcut(({ key }) => {
    if (key === "Escape") {
      if (draft) endDraft();
      // The key closes what is open above the views first.
      else if (!document.querySelector(":popover-open")) select([]);
    }
    if (key === "Delete" && !draft) void deleteSelected();
  });

  // The editor does it itself, once it has loaded its fields.
  useFocusRequest(INSPECTOR, focusField, visible && !draft && !only);

  if (draft) return <Editor key={`new ${draft.type}`} type={draft.type} draft={draft} visible={visible} />;
  // What is typed belongs to one scenario.
  if (only)
    return <Editor key={`${scenario} ${only.type} ${only.name}`} type={only.type} name={only.name} visible={visible} />;
  return (
    <aside aria-label="Inspector">
      {selection.length === 0 ? (
        <div className="empty muted">
          <MousePointerClick />
          <p>Select a component to edit it. Hold Ctrl or ⌘ to select several components or groups.</p>
        </div>
      ) : (
        <>
          {isComposite ? (
            // Its parameters above say most of what there is to know.
            <details className="parts">
              <summary data-agent="page">{selection.length} parts</summary>
              <Members />
            </details>
          ) : (
            <>
              <Picked />
              <Extend />
            </>
          )}
          <DeleteButton components={selection} />
        </>
      )}
    </aside>
  );
}

/** What the labels of the built-in groups are. */
const KINDS: Record<string, string> = {
  bus_carrier: "energy carrier",
  carrier: "technology",
  bus: "all at this bus",
  composite: "composite",
  composite_type: "all of this composite type",
};
/** More components than this are too many to look through at once. */
const PAGE = 24;

/** The items that were picked, to take each out again, and how much they are in all. */
function Picked() {
  const selection = useStore((s) => s.session!.selection);
  const groups = useStore((s) => s.session!.selected_groups);
  const components = useStore((s) => s.session!.selected_components);
  const [limit, setLimit] = useState(PAGE);
  const byType = [...Map.groupBy(selection, ({ type }) => type)];
  return (
    <>
      <div className="picked-head">
        <h2>{selection.length.toLocaleString()} selected</h2>
        <button data-agent="select" type="button" title="Select nothing (Esc)" onClick={() => select([])}>
          Clear
        </button>
      </div>
      <ul className="picked" aria-label="Selected items">
        {groups.map(({ group, label }) => (
          <Chip
            key={`${group}/${label}`}
            name={label}
            kind={KINDS[group] ?? group}
            mark={group === "composite" || group === "composite_type" ? <TypeDot type="Composite" symbol /> : <Tag />}
            onOnly={() => selectGroup(group, label)}
            onRemove={() => choose({ groups: [{ group, label }], mode: "remove" })}
          />
        ))}
        {components.slice(0, limit).map((ref) => (
          <Chip
            key={`${ref.type} ${ref.name}`}
            name={ref.name}
            kind={ref.type}
            mark={<TypeDot type={ref.type} symbol />}
            onOnly={() => select([ref])}
            onRemove={() => choose({ components: [ref], mode: "remove" })}
          />
        ))}
        {components.length > limit && (
          <li>
            <button data-agent="page" type="button" className="link" onClick={() => setLimit(limit + 4 * PAGE)}>
              {(components.length - limit).toLocaleString()} more
            </button>
          </li>
        )}
      </ul>
      <div className="picked-types" role="group" aria-label="Edit in the table">
        <Table2 />
        {byType.map(([type, refs]) => (
          <button
            data-agent="show_table.type"
            key={type}
            type="button"
            className="link"
            title={`Edit ${CATALOGUE[type].plural.replaceAll("_", " ")} in the table, where the selected ones are marked`}
            onClick={() => act("show_table", { type })}
          >
            {refs.length.toLocaleString()} {refs.length === 1 ? type : CATALOGUE[type].plural.replaceAll("_", " ")}
          </button>
        ))}
      </div>
      {groups.length > 0 && (
        <details className="parts">
          <summary data-agent="page">All components</summary>
          <Members />
        </details>
      )}
    </>
  );
}

function Chip(props: { name: string; kind: string; mark: ReactNode; onOnly: () => void; onRemove: () => void }) {
  const { name, kind, mark, onOnly, onRemove } = props;
  return (
    <li className="chip">
      <button data-agent="select" type="button" title={`${kind}: select only ${name}`} onClick={onOnly}>
        {mark} <span>{name}</span>
      </button>
      <button
        data-agent="select.mode"
        type="button"
        className="quiet icon"
        title={`Take ${name} out`}
        aria-label={`Take ${name} out`}
        onClick={onRemove}
      >
        <X />
      </button>
    </li>
  );
}

function Members() {
  const [limit, setLimit] = useState(4 * PAGE);
  const selection = useStore((s) => s.session!.selection);
  return (
    <ul className="selected">
      {selection.slice(0, limit).map((ref) => (
        <li key={ref.type + ref.name}>
          <button data-agent="select" title={`Select only ${ref.type} ${ref.name}`} onClick={() => select([ref])}>
            <TypeDot type={ref.type} symbol /> {ref.name}
          </button>
        </li>
      ))}
      {selection.length > limit && (
        <li>
          <button data-agent="page" onClick={() => setLimit(limit + 4 * PAGE)}>
            {(selection.length - limit).toLocaleString()} more
          </button>
        </li>
      )}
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
function Editor(props: { type: ComponentType; name?: string; draft?: Draft; visible: boolean }) {
  const { type, name, draft, visible } = props;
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

  const isLoading = !schema || (name !== undefined && !item);
  useFocusRequest(INSPECTOR, focusField, visible && !isLoading);
  if (!schema || isLoading) return <aside aria-label="Inspector" />;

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
      select([{ type, name: component.name }]);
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

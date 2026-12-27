import { useEffect, useMemo, type FormEvent } from "react";
import { CATALOGUE, isBranch, isBusAttribute } from "../../core/catalogue";
import {
  NEW_COMPONENT,
  editDraft,
  endDraft,
  needsBuses,
  suggestName,
  takenNames,
  type Draft,
} from "../../core/draft";
import type { Attribute, ComponentType } from "../../core/generated";
import { useFocusRequest } from "../../core/opened";
import { act, inputsVersion, loadSchema, select, useStore } from "../../core/store";
import { toValue } from "./cells";
import "./editing.css";

/** Beside the network and not on top of it, so that a click there can give the new component its bus. */
export function NewComponent() {
  const draft = useStore((s) => s.draft);
  return draft && <Form key={draft.type} draft={draft} />;
}

function focusField(): boolean {
  document.querySelector<HTMLElement>(".new-component :is(input, select):enabled")?.focus();
  return true;
}

/** What a click in the views does for a new component. */
function hintFor(type: ComponentType): string | null {
  if (type === "Bus") return "Click on the map to place it.";
  if (!needsBuses(type)) return null;
  return isBranch(type)
    ? "Click the two buses on the map or in the schematic."
    : "Click its bus on the map or in the schematic.";
}

function Form({ draft }: { draft: Draft }) {
  const { type, values } = draft;
  const schema = useStore((s) => s.schemas[type]);
  const version = useStore((s) => inputsVersion(s.session!));
  const items = useStore((s) => s.items);
  const buses = useMemo(() => items.filter((item) => item.type === "Bus"), [items]);
  const suggestion = useMemo(() => suggestName(draft, takenNames(items)), [draft, items]);
  useEffect(() => void loadSchema(type), [type, version]);
  useFocusRequest(NEW_COMPONENT, focusField, schema !== undefined);
  if (!schema) return null;

  const field = (attribute: Attribute) => {
    const id = `field-${attribute.name}`;
    const value = values[attribute.name] ?? (attribute.name === "name" ? suggestion : attribute.default) ?? "";
    const edit = (value: string | boolean) => editDraft({ [attribute.name]: value });
    return (
      <div className="field" key={attribute.name} title={attribute.description}>
        <label htmlFor={id}>
          {attribute.name}
          {attribute.unit && <small> {attribute.unit}</small>}
        </label>
        {attribute.kind === "boolean" ? (
          <input data-agent="step" id={id} type="checkbox" checked={value === true} onChange={(e) => edit(e.target.checked)} />
        ) : isBusAttribute(attribute.name) ? (
          <select data-agent="step" id={id} required={attribute.required} value={String(value)} onChange={(e) => edit(e.target.value)}>
            <option value="">{attribute.required ? "Choose a bus" : "No bus"}</option>
            {buses.map((bus) => (
              <option key={bus.name}>{bus.name}</option>
            ))}
          </select>
        ) : (
          <input data-agent="step" id={id} required={attribute.required} value={String(value)} onChange={(e) => edit(e.target.value)} />
        )}
      </div>
    );
  };

  const create = async (event: FormEvent) => {
    event.preventDefault();
    const { name, ...rest } = values;
    const component = {
      type,
      name: String(name ?? suggestion),
      values: Object.fromEntries(
        Object.entries(rest).map(([key, value]) => [key, parse(value, schema.find((a) => a.name === key)!)]),
      ),
    };
    if (!(await act("create_components", { components: [component] }))) return;
    endDraft();
    select([{ type, name: component.name }]);
  };

  const main = ["name", ...CATALOGUE[type].main_attributes];
  const others = schema.filter((a) => !main.includes(a.name));
  return (
    <form className="new-component" aria-label={`New ${type}`} data-agent="create_components" onSubmit={create}>
      <h2>New {type}</h2>
      {hintFor(type) && <p className="hint">{hintFor(type)}</p>}
      <div className="fields">
        {main.flatMap((key) => schema.filter((a) => a.name === key).map(field))}
        <details>
          <summary>{others.length} more attributes</summary>
          {others.map(field)}
        </details>
      </div>
      <div className="actions">
        <button className="primary">Create</button>
        <button data-agent="step" type="button" onClick={endDraft}>
          Cancel
        </button>
      </div>
    </form>
  );
}

const parse = (value: string | boolean, attribute: Attribute): Attribute["default"] =>
  typeof value === "boolean" ? value : (toValue(value, attribute) ?? null);

import { useEffect, useLayoutEffect, useMemo, useRef, type FormEvent } from "react";
import { CATALOGUE, isBranch, isBusAttribute } from "../../core/catalogue";
import {
  NEW_COMPONENT,
  editDraft,
  likeAnother,
  endDraft,
  leaveDraft,
  needsBuses,
  suggestName,
  takenNames,
  type Draft,
} from "../../core/draft";
import type { Attribute, ComponentType } from "../../core/generated";
import { useFocusRequest } from "../../core/opened";
import { notify } from "../../core/notice";
import { attempt, inputsVersion, loadSchema, select, useStore } from "../../core/store";
import { callAction } from "../../core/api";
import { openSeries } from "./series";
import { AttributeName } from "../../ui/AttributeName";
import { toValue } from "./cells";
import "./editing.css";

/** Beside the network and not on top of it, so that a click there can give the new component its bus. */
export function NewComponent() {
  const draft = useStore((s) => s.draft);
  return draft && <Form key={draft.id} draft={draft} />;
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
  const form = useRef<HTMLFormElement>(null);
  // The end of a layout effect comes while the form is still in the page.
  const isLoaded = schema !== undefined;
  useLayoutEffect(() => {
    const { current } = form;
    return () => {
      if (current) leaveDraft(current);
    };
  }, [isLoaded]);
  if (!schema) return null;

  const like = items.find((item) => item.type === type && item.name === draft.like);
  /** What it gets from the other one, unless something is filled in. */
  const taken = ({ name, own, default: usual }: Attribute) => {
    if (!like || name === "name" || values[name] !== undefined) return undefined;
    if (own === "always" || (own === "with a length" && Number(like.values.length ?? 0) > 0)) return undefined;
    if (like.series_attributes?.includes(name)) return `as ${like.name}`;
    return name in like.values ? (like.values[name] ?? usual) : usual;
  };
  const carriers = items.filter((item) => item.type === "Carrier");
  const field = (attribute: Attribute) => {
    const id = `field-${attribute.name}`;
    const other = taken(attribute);
    const value = values[attribute.name] ?? (attribute.kind === "boolean" ? other : other !== undefined ? "" : undefined) ?? (attribute.name === "name" ? suggestion : attribute.default) ?? "";
    const edit = (value: string | boolean) => editDraft({ [attribute.name]: value });
    return (
      <div className="field" key={attribute.name} title={attribute.description}>
        <label htmlFor={id}>
          <AttributeName of={attribute} />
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
          <input data-agent="step" id={id} list={attribute.name === "carrier" ? "known-carriers" : undefined} required={attribute.required && other === undefined} placeholder={other === undefined ? undefined : String(other)} value={String(value)} onChange={(e) => edit(e.target.value)} />
        )}
      </div>
    );
  };

  const siblings = items.filter((item) => item.type === type);
  /** The one that says most about it: of the same carrier, with a profile. */
  const usual = siblings.find(
    (item) => item.series_attributes?.includes("p_max_pu") && String(item.values.carrier ?? "").toLowerCase() === String(values.carrier ?? "").trim().toLowerCase(),
  );

  const create = async (event: FormEvent) => {
    event.preventDefault();
    const { name, ...rest } = values;
    const component = {
      type,
      name: String(name ?? suggestion),
      values: Object.fromEntries(
        Object.entries(rest).map(([key, value]) => [key, parse(value, schema.find((a) => a.name === key)!)]),
      ),
      ...(draft.like ? { like: draft.like } : {}),
    };
    let notes: string[] = [];
    const isDone = await attempt(async () => {
      ({ notes } = await callAction("create_components", { components: [component] }));
    });
    if (!isDone) return;
    if (notes.length > 0)
      notify({
        text: notes.join(" "),
        next:
          type === "Generator"
            ? { label: "Give it a profile", run: () => openSeries({ type, name: component.name, attribute: "p_max_pu" }) }
            : undefined,
      });
    // Someone who is quick has already started another one, which has to stay.
    if (useStore.getState().draft?.id !== draft.id) return;
    endDraft();
    select([{ type, name: component.name }]);
  };

  const main = ["name", ...CATALOGUE[type].main_attributes];
  const others = schema.filter((a) => !main.includes(a.name));
  return (
    <form
      ref={form}
      onKeyDown={(e) => {
        if (e.key !== "Escape" || e.nativeEvent.isComposing) return;
        e.stopPropagation();
        endDraft();
      }}
      className="new-component" aria-label={`New ${type}`} data-agent="create_components" onSubmit={create}>
      <h2>New {type}</h2>
      {hintFor(type) && <p className="hint">{hintFor(type)}</p>}
      <datalist id="known-carriers">
        {carriers.map(({ name }) => (
          <option key={name}>{name}</option>
        ))}
      </datalist>
      <div className="fields">
        {main.flatMap((key) => schema.filter((a) => a.name === key).map(field))}
        {needsBuses(type) && siblings.length > 0 && (
          <div className="field" title={`Copies the carrier, the efficiency, the profile over time and the costs, unless they depend on a length, but not the size. What you fill in counts more`}>
            <label htmlFor="field-like">Like</label>
            <select
              data-agent="create_components.components"
              id="field-like"
              value={draft.like ?? ""}
              onChange={(e) => likeAnother(e.target.value || undefined)}
            >
              <option value="">No other one</option>
              {siblings.map(({ name }) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </div>
        )}
        {usual && !draft.like && !values.p_max_pu && (
          <p className="like-hint">
            {usual.name} has a profile over time.{" "}
            <button data-agent="create_components.components" type="button" className="link" onClick={() => likeAnother(usual.name)}>
              Use its profile and costs
            </button>
          </p>
        )}
        {draft.like && <p className="like-hint">Gets the grey values of {draft.like}, where you fill in nothing else.</p>}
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

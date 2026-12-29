import { CATALOGUE, isAttached, isBranch, isBusAttribute, type Element } from "./catalogue";
import type { ComponentType, Item, Ref } from "./generated";
import { goTo } from "./opened";
import { opener } from "./opener";
import { isOnlyProposed } from "./preview";
import { choose, select, useStore } from "./store";

/** A component that the user has started to create. */
export interface Draft {
  /** Tells it from others that were started before. */
  id?: number;
  type: ComponentType;
  values: Record<string, string | boolean>;
  /** Another one of the type, whose profile and costs it gets. */
  like?: string;
}

const busFields = (type: ComponentType) => CATALOGUE[type].main_attributes.filter(isBusAttribute);
export const needsBuses = (type: ComponentType) => busFields(type).length > 0;

/** The draft with a bus in its first empty field, or else in the last one. */
export function withBus(draft: Draft, bus: string): Draft {
  const fields = busFields(draft.type);
  const used = fields.some((field) => draft.values[field] === bus);
  if (used || fields.length === 0) return draft;
  const field = fields.find((field) => !draft.values[field]) ?? fields.at(-1)!;
  return { ...draft, values: { ...draft.values, [field]: bus } };
}

/** Names are unique in the whole network, not only within a type. */
export function suggestName({ type, values }: Draft, taken: Set<string>): string {
  const { bus, bus0, bus1 } = values;
  if (isBranch(type) && !(bus0 && bus1)) return "";
  if (isAttached(type) && !bus) return "";
  const base = isBranch(type)
    ? `${bus0}-${bus1}`
    : isAttached(type)
      ? `${bus} ${type.toLowerCase()}`
      : `New ${type.toLowerCase()}`;
  let name = base;
  for (let i = 2; taken.has(name); i++) name = `${base} ${i}`;
  return name;
}

let started = 0;
const setDraft = (draft: Draft | null) => useStore.setState({ draft });
/** Where the user fills in a draft. */
export const NEW_COMPONENT = "new-component";

/** What started it, which gets the cursor back at the end. */
let before: HTMLElement | null = null;

/** Give the cursor back, unless it is elsewhere already. */
export function leaveDraft(form: HTMLElement) {
  if (useStore.getState().draft) return;
  if (form.contains(document.activeElement)) before?.focus({ preventScroll: true });
  before = null;
}

/** Start a new component, at the selected buses if there are any. */
export function startDraft(type: ComponentType, buses?: string[], values: Draft["values"] = {}) {
  const { selection } = useStore.getState().session!;
  const chosen = buses ?? selection.filter((ref) => ref.type === "Bus").map((ref) => ref.name);
  if (!useStore.getState().draft) before = opener();
  setDraft(chosen.reduce(withBus, { id: (started += 1), type, values }));
  goTo(NEW_COMPONENT);
}

export function editDraft(values: Draft["values"]) {
  const { draft } = useStore.getState();
  if (draft) setDraft({ ...draft, values: { ...draft.values, ...values } });
}

export function likeAnother(like: string | undefined) {
  const { draft } = useStore.getState();
  if (draft) setDraft({ ...draft, like });
}

export const endDraft = () => setDraft(null);

/** Whether a click gives the draft a bus, and does not select anything. */
const takesBuses = (draft: Draft | null) =>
  draft !== null && (needsBuses(draft.type) || draft.type === "Bus");

/**
 * A click in a view: select the components, or give the draft the bus that it needs.
 * Another click does nothing then, so that a slip does not lose the draft.
 */
export function pick(items: Ref[], add: boolean, bus?: Ref) {
  const { draft } = useStore.getState();
  // What the agent only proposes is not there yet.
  const real = items.filter((item) => !isOnlyProposed(item));
  if (real.length < items.length && real.length === 0) return;
  if (!takesBuses(draft)) return select(real, add);
  const found = bus ?? real.find((item) => item.type === "Bus");
  if (found && !isOnlyProposed(found)) setDraft(withBus(draft!, found.name));
}

/** A click on what a drawing shows as one thing, or as one group of them. */
export function pickDrawn(elements: Element[], add: boolean, bus?: Ref) {
  const items = elements.flatMap((element) => element.items);
  const composites = elements.filter(({ type }) => type === "Composite");
  if (composites.length === 0) return pick(items, add, bus);
  // A bus inside of it is not what the user has clicked.
  if (takesBuses(useStore.getState().draft)) return bus && pick([bus], add);
  const real = composites.filter((composite) => !composite.items.every(isOnlyProposed));
  const others = elements
    .filter(({ type }) => type !== "Composite")
    .flatMap((element) => element.items)
    .filter((item) => !isOnlyProposed(item));
  // What the agent only proposes is not there yet.
  if (real.length + others.length === 0) return;
  choose({
    groups: real.map(({ name }) => ({ group: "composite", label: name })),
    components: others,
    mode: add ? "toggle" : "replace",
  });
}

/** The buses that a draft connects so far, to show them in the views. */
export const draftBuses = (draft: Draft | null): string[] =>
  draft ? busFields(draft.type).flatMap((field) => draft.values[field] || []).map(String) : [];

export const takenNames = (items: Item[]) => new Set(items.map((item) => item.name));

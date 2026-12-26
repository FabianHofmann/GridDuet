import { create } from "zustand";
import type { BlockChange } from "../../../core/generated";
import type { Content } from "./content";

export interface Form {
  /** Its report belongs to this network. */
  network: number;
  /** Of the block that it changes, or null for a new one. */
  id: string | null;
  /** The block as it was when the form was opened. */
  was: Content;
  now: Content;
}

/**
 * The open forms of all networks. They outlive the page, which closes with its tab, and a
 * change of their block.
 */
export const useForms = create<{ forms: Record<string, Form> }>(() => ({ forms: {} }));

const put = (forms: Record<string, Form>) => useForms.setState({ forms });

let count = 0;
/** The copy of a network has blocks with the same ids. */
export const formKey = (network: number, id: string) => `${network} ${id}`;

export function openForm(network: number, id: string | null, content: Content) {
  const key = formKey(network, id ?? `new-${(count += 1)}`);
  const { forms } = useForms.getState();
  if (!forms[key]) put({ ...forms, [key]: { network, id, was: content, now: content } });
}

export function changeForm(key: string, changes: Partial<Content>) {
  const { forms } = useForms.getState();
  const form = forms[key];
  if (form) put({ ...forms, [key]: { ...form, now: { ...form.now, ...changes } } });
}

export function closeForm(key: string) {
  const { [key]: _, ...others } = useForms.getState().forms;
  put(others);
}

/** Only what was changed in the form, because the agent may have changed the rest since. */
export function changesOf({ was, now }: Form): Omit<BlockChange, "id"> {
  const changed = Object.entries(now).filter(
    ([key, value]) => key !== "kind" && JSON.stringify(value) !== JSON.stringify(was[key as keyof Content]),
  );
  return Object.fromEntries(changed);
}

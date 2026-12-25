import { create } from "zustand";
import type { FormulationEntry, ShowConstraintsArgs } from "../../core/generated";

/** What is typed, but not saved yet. */
export interface Draft {
  name: string;
  text: string;
  /** The definition that it started from, or null for a new one. */
  base: string | null;
}

/** The part of the panel that is open: one constraint, a new one, or the formulation. */
export type Open = { override: string } | "new" | "formulation" | null;
export type Kind = NonNullable<ShowConstraintsArgs["kind"]>;

interface Constraints {
  /** Drafts belong to one network. */
  network: number | null;
  open: Open;
  /** By the name of the constraint. The new one has an empty name. */
  drafts: Record<string, Draft>;
  search: string;
  kind: Kind | null;
}

const START: Constraints = { network: null, open: null, drafts: {}, search: "", kind: "constraints" };

/** It stays while another tab is open. */
export const useConstraints = create<Constraints>(() => START);

export const enter = (network: number) => {
  if (useConstraints.getState().network !== network) useConstraints.setState({ ...START, network });
};

export const show = (open: Open) => useConstraints.setState({ open });

/** Keep a draft, or drop it if it says nothing new. */
export function keep(key: string, draft: Draft | null) {
  const { [key]: _, ...others } = useConstraints.getState().drafts;
  const isSame = draft === null || draft.text === draft.base;
  useConstraints.setState({ drafts: isSame ? others : { ...others, [key]: draft } });
}

export function startNew(name: string, text: string) {
  keep("", { name, text, base: null });
  show("new");
}

const indent = (text: string, by: number) =>
  text.trimEnd().replace(/^(?=.)/gm, " ".repeat(by));

/** An override that starts with what PyPSA does now. */
export const toChange = ({ kind, key, definition }: FormulationEntry) =>
  kind === "objective"
    ? `objective:\n${indent(definition, 2)}\n`
    : `${kind}:\n  ${key}:\n${indent(definition, 4)}\n`;

export const toRemove = ({ kind, key }: FormulationEntry) => `${kind}:\n  ${key}: null\n`;

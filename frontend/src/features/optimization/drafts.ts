import { create } from "zustand";
import type { FormulationEntry, ShowOptimizationArgs } from "../../core/generated";

/** What is typed, but not saved yet. */
export interface Draft {
  name: string;
  text: string;
  /** The definition that it started from, or null for a new one. */
  base: string | null;
}

/** The part that is open: the settings, which come first, a constraint, a draft of a new one, the examples, or all of PyPSA. */
export type Open = { override: string } | { draft: string } | "new" | "settings" | "formulation" | null;
export type Kind = NonNullable<ShowOptimizationArgs["kind"]>;

interface Constraints {
  /** Drafts belong to one network. */
  network: number | null;
  open: Open;
  /** By the name of the constraint. New ones have a number after a colon. */
  drafts: Record<string, Draft>;
  search: string;
  kind: Kind | null;
}

const START: Constraints = { network: null, open: null, drafts: {}, search: "", kind: "constraints" };

/** It stays while another tab is open. */
export const useConstraints = create<Constraints>(() => START);

/** What was open in the other networks, with the drafts there. */
const others = new Map<number | null, Constraints>();

export const enter = (network: number) => {
  const now = useConstraints.getState();
  if (now.network === network) return;
  others.set(now.network, now);
  useConstraints.setState(others.get(network) ?? { ...START, network });
};

export const show = (open: Open) => useConstraints.setState({ open });

/** Keep a draft, or drop it if it says nothing new. */
export function keep(key: string, draft: Draft | null) {
  const { [key]: _, ...others } = useConstraints.getState().drafts;
  const isSame = draft === null || draft.text === draft.base;
  useConstraints.setState({ drafts: isSame ? others : { ...others, [key]: draft } });
}

let started = 0;

export function startNew(name: string, text: string) {
  const key = `:${++started}`;
  keep(key, { name, text, base: null });
  show({ draft: key });
}

const indent = (text: string, by: number) =>
  text.trimEnd().replace(/^(?=.)/gm, " ".repeat(by));

/** An override that starts with what PyPSA does now. */
export const toChange = ({ kind, key, definition }: FormulationEntry) =>
  kind === "objective"
    ? `objective:\n${indent(definition, 2)}\n`
    : `${kind}:\n  ${key}:\n${indent(definition, 4)}\n`;

export const toRemove = ({ kind, key }: FormulationEntry) => `${kind}:\n  ${key}: null\n`;

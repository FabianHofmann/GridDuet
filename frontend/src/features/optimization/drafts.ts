import { create } from "zustand";
import { callAction, storageKey } from "../../core/api";
import { openPanel } from "../../core/opened";
import { showError, useStore } from "../../core/store";
import { useUnsaved } from "../../core/unsaved";
import type { FormulationEntry, ShowOptimizationArgs } from "../../core/generated";

/** What is typed, but not saved yet. */
export interface Draft {
  name: string;
  text: string;
  /** The definition that it started from, or null for a new one. */
  base: string | null;
}

/** The part that is open: the settings, which come first, the sensitivity, the workflow, a constraint, a draft of a new one, the examples, or all of PyPSA. */
export type Open = { override: string } | { draft: string } | "new" | "settings" | "sensitivity" | "workflow" | "formulation" | null;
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

const STORED = storageKey("constraints");

/** What each network had when the page was loaded the last time. */
function stored(): [number | null, Constraints][] {
  try {
    return JSON.parse(sessionStorage.getItem(STORED) ?? "[]");
  } catch {
    return [];
  }
}

/** What was open in the other networks, with the drafts there. */
const others = new Map<number | null, Constraints>(stored());

/** It stays while another tab is open, and when the page is loaded again. */
export const useConstraints = create<Constraints>(() => START);

const isNewKey = (key: string) => key.startsWith(":");

/** Save all drafts of the shown network. The first that PyPSA refuses is opened. */
async function saveAll(): Promise<boolean> {
  const drafts = Object.entries(useConstraints.getState().drafts);
  for (const [key, { name, text, base }] of drafts) {
    try {
      const { overrides } = await callAction("get_overrides");
      const now = overrides.find((override) => override.name === name.trim());
      if (!isNewKey(key) && now?.definition !== base)
        throw new Error(`The custom constraint ${name} has changed meanwhile. Compare it with yours, and then save or discard your changes.`);
      await callAction("set_override", { name: name.trim(), definition: text, replace: !isNewKey(key) });
      keep(key, null);
      const { open } = useConstraints.getState();
      // The draft was open, so what has come of it takes its place.
      if (open !== null && typeof open === "object" && "draft" in open && open.draft === key) show({ override: name.trim() });
    } catch (error) {
      show(isNewKey(key) ? { draft: key } : { override: key });
      openPanel("optimization");
      showError(error);
      return false;
    }
  }
  return true;
}

useConstraints.subscribe((now, before) => {
  if (now.network !== null) sessionStorage.setItem(STORED, JSON.stringify([...others, [now.network, now]]));
  if (now.drafts === before.drafts) return;
  const drafts = Object.values(now.drafts);
  const names = drafts.map(({ name }) => name || "without a name").join(", ");
  useUnsaved.setState({
    unsaved:
      drafts.length === 0
        ? null
        : {
            what: `the custom constraint${drafts.length > 1 ? "s" : ""} ${names}`,
            text: JSON.stringify([now.network, now.drafts]),
            save: saveAll,
          },
  });
});

export const enter = (network: number) => {
  const now = useConstraints.getState();
  if (now.network === network) return;
  others.set(now.network, now);
  useConstraints.setState(others.get(network) ?? { ...START, network });
};

export const show = (open: Open) => useConstraints.setState({ open });

export function openPage(page: "settings" | "sensitivity" | "workflow") {
  enter(useStore.getState().session!.network.id);
  show(page);
  openPanel("optimization");
}

/** Keep a draft, or drop it if it says nothing new. */
export function keep(key: string, draft: Draft | null) {
  const { [key]: _, ...others } = useConstraints.getState().drafts;
  const isSame = draft === null || draft.text === draft.base;
  useConstraints.setState({ drafts: isSame ? others : { ...others, [key]: draft } });
}

/** Above those from before the page was loaded again. */
let started = Math.max(
  0,
  ...[...others.values()].flatMap(({ drafts }) => Object.keys(drafts).filter(isNewKey).map((key) => Number(key.slice(1)))),
);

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

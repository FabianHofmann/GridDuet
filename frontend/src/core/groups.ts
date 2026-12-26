import { useEffect, useMemo, useState } from "react";
import { create } from "zustand";
import { callAction } from "./api";
import { refKey } from "./catalogue";
import type { Groups, Inside, SelectedGroup, Selection } from "./generated";
import { EVERYTHING, choose, inputsVersion, showError, useStore } from "./store";

const useLoaded = create<{ found: Groups | null; network: number | null }>(() => ({
  found: null,
  network: null,
}));

/** The state of the network that was asked for last, so that several views ask once. */
let asked: string | null = null;
let users = 0;

/** The groups and composites of the network, or null until they are loaded. */
export function useGroups(): Groups | null {
  const version = useStore((s) => inputsVersion(s.session!));
  const network = useStore((s) => s.session!.network.id);
  const loaded = useLoaded();
  useEffect(() => {
    users += 1;
    return () => {
      users -= 1;
      // The next one may belong to another server, after the connection was lost.
      if (users === 0) asked = null;
    };
  }, []);
  useEffect(() => {
    const wanted = `${network} ${version}`;
    if (asked === wanted) return;
    asked = wanted;
    callAction("get_groups", { limit: EVERYTHING })
      .then((found) => asked === wanted && useLoaded.setState({ found, network }))
      .catch(showError);
  }, [version, network]);
  return loaded.network === network ? loaded.found : null;
}

/** The next level below a label, or null until it is loaded. */
export function useInside(group: string, label: string): Inside | null {
  const version = useStore((s) => inputsVersion(s.session!));
  const [inside, setInside] = useState<Inside | null>(null);
  useEffect(() => {
    let current = true;
    callAction("get_groups", { group, label, limit: EVERYTHING })
      .then((found) => current && setInside(found.inside ?? null))
      // The label may just have gone, and the list above follows in a moment.
      .catch(() => current && setInside(null));
    return () => {
      current = false;
    };
  }, [version, group, label]);
  return inside;
}

/** The groups that the user has not added. PyPSA calls the first two of them carriers. */
export const BUILT_IN: Record<string, { title: string; hint: string }> = {
  bus_carrier: { title: "Energy carrier", hint: "What the buses carry, such as electricity or hydrogen" },
  carrier: { title: "Technology", hint: "The carrier of generators, links and all else that is no bus" },
  composite_type: { title: "Composite type", hint: "Technologies of several components, each with its composites" },
};

/** Select all that belongs to a label. With `add`, add it to the selection, or take it out. */
export const selectGroup = (group: string, label: string, add = false) =>
  choose({ groups: [{ group, label }], mode: add ? "toggle" : "replace" });

/** Tells which labels of a group were picked. The group `composite` has the composites. */
export function usePicked(group: string): Set<string> {
  const picked = useStore((s) => s.session!.selected_groups);
  return useMemo(
    () => new Set(picked.filter((one) => one.group === group).map(({ label }) => label)),
    [picked, group],
  );
}

/** Tells if a composite is selected: it is one element, however its parts were selected. */
export function useIsWhole(): (parts: { type: string; name: string }[]) => boolean {
  const selection = useStore((s) => s.session!.selection);
  return useMemo(() => {
    const selected = new Set(selection.map(refKey));
    return (parts) => parts.length > 0 && parts.every((part) => selected.has(refKey(part)));
  }, [selection]);
}

/** The only item that is selected, if it is a group or a composite. */
export const onlyGroup = ({ selected_groups, selected_components }: Selection): SelectedGroup | null =>
  selected_groups.length === 1 && selected_components.length === 0 ? selected_groups[0]! : null;

/** What a dialog for groups and composites is about. Without a name, it is something new. */
export type Editing =
  | { kind: "group"; name?: string }
  | { kind: "type"; name?: string }
  | { kind: "composite"; type: string; name?: string };

export const useEditing = create<{
  editing: Editing | null;
  /** Changes each time a form starts anew. */
  count: number;
}>(() => ({ editing: null, count: 0 }));
export const edit = (editing: Editing | null) =>
  useEditing.setState(({ count }) => ({ editing, count: count + 1 }));

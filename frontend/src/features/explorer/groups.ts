import { useEffect, useState } from "react";
import { create } from "zustand";
import { callAction } from "../../core/api";
import type { Groups, Inside } from "../../core/generated";
import { EVERYTHING, act, inputsVersion, showError, useStore } from "../../core/store";

const useLoaded = create<{ found: Groups | null; network: number | null }>(() => ({
  found: null,
  network: null,
}));

/** The groups and composites of the network, or null until they are loaded. */
export function useGroups(): Groups | null {
  const version = useStore((s) => inputsVersion(s.session!));
  const network = useStore((s) => s.session!.network.id);
  const loaded = useLoaded();
  useEffect(() => {
    let current = true;
    callAction("get_groups", { limit: EVERYTHING })
      .then((found) => current && useLoaded.setState({ found, network }))
      .catch(showError);
    return () => {
      current = false;
    };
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

/** Select all that belongs to a label, or add it to the selection. */
export function selectGroup(group: string, label: string, add = false) {
  useStore.setState({ draft: null });
  void act("select_group", { group, label, add });
}

/** What a dialog of the explorer is about. Without a name, it is something new. */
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

import { useEffect, useState } from "react";
import { create } from "zustand";
import { callAction } from "./api";
import type { Groups, Inside } from "./generated";
import { EVERYTHING, act, inputsVersion, showError, useStore } from "./store";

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

/** The groups that every network has. PyPSA calls both of them carriers. */
export const BUILT_IN: Record<string, { title: string; hint: string }> = {
  bus_carrier: { title: "Energy carrier", hint: "What the buses carry, such as electricity or hydrogen" },
  carrier: { title: "Technology", hint: "The carrier of generators, links and all else that is no bus" },
};

/** Select all that belongs to a label, or add it to the selection. */
export function selectGroup(group: string, label: string, add = false) {
  useStore.setState({ draft: null });
  void act("select_group", { group, label, add });
}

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

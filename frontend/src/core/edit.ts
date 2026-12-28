import { create } from "zustand";
import { partsByComposite } from "./composites";
import type { ComponentType } from "./generated";
import { edit, onlyGroup } from "./groups";
import { leaveField, openPanel } from "./opened";
import { useStore } from "./store";

/** The row that the table puts the cursor into, once it is open. */
export const useEdited = create<{ row: { type: ComponentType; name: string | null } | null }>(() => ({ row: null }));

/** The type whose list was used last, which the table follows if it is open. */
export const useListedType = create<{ type: ComponentType | null; count: number }>(() => ({ type: null, count: 0 }));
export const showType = (type: ComponentType) => useListedType.setState(({ count }) => ({ type, count: count + 1 }));

/** Go to the table of a type, to a component there or else to the first one that is selected. */
export function editInTable(type: ComponentType, name?: string) {
  const { selection } = useStore.getState().session!;
  leaveField();
  const row = { type, name: name ?? selection.find((ref) => ref.type === type)?.name ?? null };
  useEdited.setState({ row });
  // A component that is gone by now must not take the cursor when it comes back.
  setTimeout(() => useEdited.getState().row === row && useEdited.setState({ row: null }), 3000);
  openPanel("components");
}

/** Edit what is selected where that is possible: a composite in its form, all else in the table. */
export function editSelected() {
  const { session, items } = useStore.getState();
  const { selection } = session!;
  const group = onlyGroup(session!);
  const type = group?.group === "composite" && partsByComposite(items).get(group.label)?.[0]?.composite_type;
  if (type) return edit({ kind: "composite", type, name: group.label });
  if (selection[0]) return editInTable(selection[0].type);
  openPanel("components");
}

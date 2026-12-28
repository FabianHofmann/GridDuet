import type { Ref, Selection } from "../../core/generated";

const AT_BUSES = new Set(["bus_carrier", "bus"]);

/**
 * What of the selection gets the label of a group. An energy carrier or a bus stands for
 * its buses, and what is there follows them. Else a heat pump would count as heat with the
 * electricity that it takes, too.
 */
export function toAssign({ selection, selected_groups: picked, selected_components: single }: Selection): Ref[] {
  const areBuses = picked.length > 0 && picked.every(({ group }) => AT_BUSES.has(group));
  const own = new Set(single.map(({ type, name }) => `${type} ${name}`));
  return selection.filter(({ type, name }) => {
    // Carriers and constraints do not belong to a group.
    if (type === "Carrier" || type === "GlobalConstraint") return false;
    return !areBuses || type === "Bus" || own.has(`${type} ${name}`);
  });
}

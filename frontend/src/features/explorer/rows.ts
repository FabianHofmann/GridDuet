import type { EditGroupArgs, GroupInfo } from "../../core/generated";

/** A label in the form. */
export interface Row {
  /** Its name before, or null if it is new. */
  old: string | null;
  name: string;
  values: Record<string, string>;
}

export const toRows = (group: GroupInfo): Row[] =>
  group.labels.map(({ name, values }) => ({
    old: name,
    name,
    values: Object.fromEntries(
      Object.entries(values).map(([column, value]) => [column, value === null ? "" : String(value)]),
    ),
  }));

/** What has to change so that a group has these labels. Empty rows do not count. */
export function changesTo(name: string, before: Row[], rows: Row[]): EditGroupArgs {
  const given = rows.filter((row) => row.old !== null || row.name.trim() !== "");
  const kept = new Set(given.map(({ old }) => old));
  const known = new Map(before.map((row) => [row.old, row]));
  const labels: Record<string, Record<string, string>> = {};
  const rename: Record<string, string> = {};
  for (const { old, name, values } of given) {
    const label = name.trim();
    const previous = old === null ? undefined : known.get(old);
    if (old !== null && label !== old) rename[old] = label;
    const changed = Object.entries(values).filter(
      ([column, value]) => value !== (previous?.values[column] ?? ""),
    );
    if (old === null || changed.length > 0) labels[label] = Object.fromEntries(changed);
  }
  const remove = before.map(({ name }) => name).filter((name) => !kept.has(name));
  // Without any, a new group takes the labels that the components have already.
  const isBare = before.length === 0 && given.length === 0;
  return {
    name,
    ...(isBare ? {} : { labels }),
    ...(Object.keys(rename).length > 0 ? { rename } : {}),
    ...(remove.length > 0 ? { remove } : {}),
  };
}

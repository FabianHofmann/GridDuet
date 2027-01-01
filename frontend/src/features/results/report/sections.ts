import type { Block, NewBlock } from "../../../core/generated";

/** The section that each block is in, by its position. Null before the first one. */
export function sectionAt(blocks: Block[], index: number): string | null {
  return blocks.slice(0, index).findLast(({ kind }) => kind === "section")?.id ?? null;
}

/** The ids with one of them moved to the end of a section, or before the first one. `end_of` in `numbering.py` does the same. */
export function movedTo(blocks: Block[], id: string, section: string | null): string[] {
  const others = blocks.filter((block) => block.id !== id);
  const start = section === null ? 0 : others.findIndex((block) => block.id === section) + 1;
  const next = others.findIndex(({ kind }, i) => i >= start && kind === "section");
  return others.map((block) => block.id).toSpliced(next < 0 ? others.length : next, 0, id);
}

/** Such as "2.1 Prices". */
export const headingOf = ({ label, title }: Block) => `${label.replace("Section ", "")} ${title}`;

/** What was changed in Analyze since the figure was opened there, as a change of its block. */
export function changesFrom(before: Taken, now: Taken): Taken {
  const isSame = (key: keyof Taken) => JSON.stringify(before[key] ?? null) === JSON.stringify(now[key] ?? null);
  const changes: Record<string, unknown> = {};
  for (const key of KEYS) if (!isSame(key)) changes[key] = now[key];
  // What suits another statistic by itself is not what was shown.
  if ("metric" in changes || "chart" in changes) for (const key of ["group_by", "split_by", "part"] as const) changes[key] = now[key];
  return changes;
}

const KEYS = ["metric", "chart", "group_by", "split_by", "where", "components", "cases", "in_groups", "per", "most", "lines", "lines_by", "second", "part", "snapshot"] as const;
type Taken = Pick<NewBlock, (typeof KEYS)[number]>;

/** For each map of half the width, the first one of those that follow each other. They have the same scale. */
export function rowsOfMaps(blocks: Pick<Block, "id" | "kind" | "chart" | "width">[]) {
  let row: string | null = null;
  return blocks.map(({ id, kind, chart, width }) => {
    row = kind === "chart" && chart === "map" && width === "half" ? (row ?? id) : null;
    return row === null ? null : { id, row };
  });
}

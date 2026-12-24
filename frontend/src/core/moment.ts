import { useMemo } from "react";
import { callAction } from "./api";
import type { ResultTables, SnapshotState } from "./generated";
import { EVERYTHING, showError, useStore } from "./store";

/** Raised with each request, so that a late answer cannot replace a newer one. */
let latest = 0;

/** Show the results of one snapshot in all views, or of the whole period with null. */
export async function showMoment(index: number | null): Promise<void> {
  const request = ++latest;
  if (index === null) return useStore.setState({ moment: null });
  const { results } = useStore.getState();
  try {
    const moment = await callAction("get_snapshot", { index, limit: EVERYTHING });
    const isCurrent = request === latest && useStore.getState().results === results;
    if (isCurrent && "branches" in moment) useStore.setState({ moment });
  } catch (error) {
    if (request === latest) showError(error);
  }
}

export interface Flow {
  /** Share of the capacity, or null if the capacity is zero. */
  loading: number | null;
  /** From bus0 to bus1, at one moment only. */
  power: number | null;
}

const number = (value: unknown) => (typeof value === "number" ? value : null);

/** The flow of each branch, by name. PyPSA has no name twice. */
function flows(results: ResultTables | null, moment: SnapshotState | null) {
  const rows = moment
    ? moment.branches.map((b) => [b.name, b.loading, b.power] as const)
    : (results?.tables ?? [])
        .filter(({ columns }) => columns.some(({ key }) => key === "max_loading"))
        .flatMap(({ rows }) => rows)
        .map((row) => [String(row.name), row.max_loading, null] as const);
  return new Map<string, Flow>(
    rows.map(([name, loading, power]) => [name, { loading: number(loading), power: number(power) }]),
  );
}

function prices(results: ResultTables | null, moment: SnapshotState | null) {
  const rows = moment
    ? moment.buses.map((bus) => [bus.name, bus.price] as const)
    : (results?.tables.find(({ type }) => type === "Bus")?.rows ?? []).map(
        (row) => [String(row.name), row.mean_price] as const,
      );
  return new Map(rows.map(([name, price]) => [name, number(price)]));
}

/** What the views draw: the highest loading, or the flows of the chosen moment. */
export function useFlows() {
  const results = useStore((s) => s.results);
  const moment = useStore((s) => s.moment);
  return useMemo(
    () => ({ flows: flows(results, moment), prices: prices(results, moment), moment }),
    [results, moment],
  );
}

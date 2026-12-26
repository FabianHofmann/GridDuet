import { useMemo } from "react";
import { create } from "zustand";
import { callAction } from "./api";
import type { Exchange, ResultTables, SnapshotState } from "./generated";
import { EVERYTHING, showError, useStore } from "./store";

/** Raised with each request, so that a late answer cannot replace a newer one. */
let latest = 0;

/** The last request, to wait for. */
let pending: Promise<unknown> = Promise.resolve();
export const momentShown = () => pending;

export function showMoment(index: number | null): Promise<boolean> {
  const request = load(index);
  pending = request;
  return request;
}

/** Show one snapshot in all views, or the whole period with null. False if that failed. */
async function load(index: number | null): Promise<boolean> {
  const request = ++latest;
  if (index === null) {
    useStore.setState({ moment: null });
    return true;
  }
  const { resultsId } = useStore.getState();
  try {
    const moment = await callAction("get_snapshot", { index, limit: EVERYTHING });
    const isCurrent = request === latest && useStore.getState().resultsId === resultsId;
    if (isCurrent && "branches" in moment) useStore.setState({ moment });
    return true;
  } catch (error) {
    if (request === latest) showError(error);
    return false;
  }
}

/** Whether the snapshots play like a film. */
export const usePlaying = create<{ playing: boolean }>(() => ({ playing: false }));
export const setPlaying = (playing: boolean) => usePlaying.setState({ playing });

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

/** What each composite gives and takes, by its name. */
const exchangesOf = (results: ResultTables | null, moment: SnapshotState | null): Map<string, Exchange[]> =>
  Map.groupBy((moment ?? results)?.exchanges ?? [], ({ composite }) => composite);

/**
 * What the views draw: the highest loading, or the flows of the chosen moment. For
 * composites, the energy of the whole period, or the power of that moment.
 */
export function useFlows(withResults = true) {
  const results = useStore((s) => (withResults ? s.results : null));
  const moment = useStore((s) => (withResults ? s.moment : null));
  return useMemo(
    () => ({ flows: flows(results, moment), prices: prices(results, moment), exchanges: exchangesOf(results, moment), moment }),
    [results, moment],
  );
}

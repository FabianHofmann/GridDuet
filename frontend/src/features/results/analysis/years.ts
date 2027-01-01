import type { Analysis, CaseYear, OpenNetwork } from "../../../core/generated";
import { number } from "./numbers";

/** A line for each network, run and scenario, and not for each technology. */
export const PATHWAY = "pathway";

export interface YearLine {
  key: string;
  label: string;
  color: string;
  /** In the order of the years. Null where there is no value, which leaves a gap. */
  points: { place: CaseYear; value: number | null }[];
}
export interface YearPanel {
  /** Null for all of them, with a line for each. */
  pathway: string | null;
  lines: YearLine[];
}

/** Whether the open networks have several years to show, in periods or one for each network. */
export const haveYears = (networks: Pick<OpenNetwork, "year" | "periods">[]) =>
  networks.some(({ periods }) => periods.length > 1) || new Set(networks.flatMap(({ periods, year }) => (periods.length ? periods : (year ?? [])))).size > 1;

/** The panels of the chart: one with all pathways, or one for each with its groups. */
export function panelsOf({ groups, years = [], is_sum }: Pick<Analysis, "groups" | "years" | "is_sum">, byPathway: boolean): YearPanel[] {
  const places = [...years].sort((a, b) => a.year - b.year);
  const values = new Map(groups.map((group) => [JSON.stringify([group.key, group.case]), number(group.total)]));
  const lineOf = ({ key, label, color }: Analysis["groups"][number], own: CaseYear[]): YearLine => ({
    key,
    label,
    color,
    points: own.map((place) => {
      const value = values.get(JSON.stringify([key, place.case]));
      // Nothing of a sum is zero, and of a mean it is no value.
      return { place, value: value ?? (is_sum && !byPathway ? 0 : null) };
    }),
  });
  const first = [...new Map(groups.map((group) => [group.key, group])).values()];
  const names = [...new Set(years.map(({ pathway }) => pathway))];
  if (byPathway) return [{ pathway: null, lines: first.map((group) => lineOf(group, places.filter(({ pathway }) => pathway === group.key))) }];
  return names.map((pathway) => {
    const own = places.filter((place) => place.pathway === pathway);
    return { pathway, lines: first.map((group) => lineOf(group, own)) };
  });
}

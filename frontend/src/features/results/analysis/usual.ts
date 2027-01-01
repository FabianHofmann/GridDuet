import type { AnalysisChoices } from "../../../core/generated";
import type { View } from "./state";
import { PATHWAY } from "./years";

/**
 * How a chart is grouped and split, as far as nothing is chosen. The server does the same
 * in `usual_groups`.
 */
export function usualGroups(
  metric: AnalysisChoices["metrics"][number],
  view: View,
  groupBy: string | null | undefined,
  splitBy: string | null,
  areComposites: boolean,
): { groupBy: string; splitBy: string | null } {
  if (groupBy) return { groupBy, splitBy };
  // A whole balance is always zero.
  if (view === "years") return { groupBy: ["energy_balance", "net_balance"].includes(metric.key) ? (metric.split_by ?? metric.group_by) : PATHWAY, splitBy };
  // Other charts have no split, also if one was chosen for the bars.
  const split = view === "bars" || view === "table" ? splitBy : null;
  if (areComposites && split !== "composite") return { groupBy: "composite", splitBy };
  if (view === "bars" && split === null) return { groupBy: metric.group_by, splitBy: metric.split_by };
  if (split !== null && split === metric.split_by) return { groupBy: metric.group_by, splitBy };
  return { groupBy: metric.split_by ?? metric.group_by, splitBy };
}

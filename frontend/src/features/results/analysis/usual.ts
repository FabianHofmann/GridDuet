import type { AnalysisChoices } from "../../../core/generated";
import type { View } from "./state";

/** How a chart is grouped and split, as far as nothing is chosen. The server does the same. */
export function usualGroups(
  metric: AnalysisChoices["metrics"][number],
  view: View,
  groupBy: string | null | undefined,
  splitBy: string | null,
): { groupBy: string; splitBy: string | null } {
  if (groupBy) return { groupBy, splitBy };
  if (view === "bars" && splitBy === null) return { groupBy: metric.group_by, splitBy: metric.split_by };
  if (splitBy !== null && splitBy === metric.split_by) return { groupBy: metric.group_by, splitBy };
  return { groupBy: metric.split_by ?? metric.group_by, splitBy };
}

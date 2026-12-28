import { useScope } from "../../../core/scope";
import type { Resolved } from "./state";

const BALANCES: string[] = ["energy_balance", "net_balance"];

/** Says why the chart is empty if nothing in it is selected. */
export function EmptyNote({ setup }: { setup: Resolved }) {
  const { shown } = useScope();
  const { metric, filters } = setup;
  if (shown.refs === null) return null;
  const label = metric.label[0]!.toLowerCase() + metric.label.slice(1);
  // What is stored and used again cancels out, which does not mean that there is nothing.
  const isZero = BALANCES.includes(metric.key);
  return (
    <p className="warning empty-note" role="note" aria-label="Selection">
      {isZero ? `By these groups, the ${label} is zero for ` : `No ${label} for `}
      <strong>{shown.name}</strong>
      {filters > 0 && " with this filter"}
    </p>
  );
}

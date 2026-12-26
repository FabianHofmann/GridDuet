import { select } from "../../../core/store";
import { showSelection, useScope } from "./scope";
import type { Resolved } from "./state";

const BALANCES: string[] = ["energy_balance", "net_balance"];

/** Says which part of the network the chart shows, with the way back to all of it. */
export function SelectionNote({ setup, isEmpty }: { setup: Resolved; isEmpty: boolean }) {
  const { shown, picked } = useScope();
  const { metric, filters } = setup;
  const label = metric.label[0]!.toLowerCase() + metric.label.slice(1);
  // What is stored and used again cancels out, which does not mean that there is nothing.
  const isZero = BALANCES.includes(metric.key);
  return (
    <p className="selection-note" role="note" aria-label="Selection">
      {shown.refs === null ? (
        <span>{picked ? "Shows the whole network." : "Shows the whole network. Select something to see only that."}</span>
      ) : (
        <span className={isEmpty ? "scope-chip warning" : "scope-chip"}>
          <span>
            {!isEmpty ? "Only " : isZero ? `By these groups, the ${label} is zero for ` : `No ${label} for `}
            <strong>{shown.name}</strong>
            {isEmpty && filters > 0 && " with this filter"}
          </span>
          <button data-agent="show_statistics.components select" onClick={() => select([])}>
            Show the whole network
          </button>
        </span>
      )}
      {picked?.refs && (
        <button
          data-agent="show_statistics.components"
          title={`Selected in the chart: ${picked.name}`}
          onClick={showSelection}
        >
          Only the selection
        </button>
      )}
    </p>
  );
}

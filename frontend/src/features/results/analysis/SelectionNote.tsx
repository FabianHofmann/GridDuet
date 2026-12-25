import { select } from "../../../core/store";
import { showSelection, useScope } from "./scope";
import type { Resolved } from "./state";

/** Says which part of the network the chart shows, with the way back to all of it. */
export function SelectionNote(props: {
  setup: Resolved;
  isEmpty: boolean;
  /** The energy carrier of the chart, if it is not the one that suits the selection. */
  otherCarrier: string | null;
}) {
  const { setup, isEmpty, otherCarrier } = props;
  const { shown, picked } = useScope();
  const { metric, filters } = setup;
  const label = metric.label[0]!.toLowerCase() + metric.label.slice(1);
  return (
    <p className="selection-note" role="note" aria-label="Selection">
      {shown.refs === null ? (
        <span>{picked ? "Shows the whole network." : "Shows the whole network. Select something to see only that."}</span>
      ) : (
        <span className={isEmpty ? "scope-chip warning" : "scope-chip"}>
          <span>
            {isEmpty ? `No ${label} for ` : "Only "}
            <strong>{shown.name}</strong>
            {isEmpty && otherCarrier && ` at ${otherCarrier}`}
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

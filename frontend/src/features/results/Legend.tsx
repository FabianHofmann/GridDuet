import { X } from "lucide-react";
import { drawChanges, largest, nameOf, useChanges } from "../../core/changes";
import { CHANGE_GRADIENT } from "../../core/colors";
import type { ExplainedChanges } from "../../core/generated";
import { useStore } from "../../core/store";
import { Ramp } from "../../ui/Ramp";
import "./results.css";

export function Legend() {
  const results = useStore((s) => s.results);
  const moment = useStore((s) => s.moment);
  const { data, isDrawn } = useChanges();
  if (!results) return null;
  if (isDrawn && data?.has_results) return <OfChanges data={data} />;
  return (
    <span className="legend" data-floats>
      {moment ? "Loading" : "Highest loading"}: 0 % <Ramp /> 100 %
    </span>
  );
}

/** What the colours say while the drawing compares two cases. */
function OfChanges({ data }: { data: ExplainedChanges }) {
  const { price, use } = largest(data.elements);
  const percent = Math.round(use * 100);
  return (
    <span className="legend of-changes" data-floats>
      <span>
        <b>
          {nameOf(data.before)} → {nameOf(data.after)}
        </b>
        <button data-agent="show_changes.draw" className="quiet icon" aria-label="Show the results again" title="Show the results again" onClick={() => drawChanges(false)}>
          <X />
        </button>
      </span>
      {price > 0 && (
        <span>
          Mean price: −{price.toFixed(2)} <Ramp gradient={CHANGE_GRADIENT} /> +{price.toFixed(2)}
        </span>
      )}
      {use > 0 && (
        <span>
          Mean use: −{percent} <Ramp gradient={CHANGE_GRADIENT} /> +{percent} points
        </span>
      )}
      {price === 0 && use === 0 && <span>No price and no use changes.</span>}
    </span>
  );
}

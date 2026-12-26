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
  const ends = [...largest(data.elements)].filter(([, most]) => most > 0);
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
      {ends.map(([unit, most]) =>
        unit === null ? (
          <span key="use">
            Mean use: −{Math.round(most * 100)} <Ramp gradient={CHANGE_GRADIENT} /> +{Math.round(most * 100)} points
          </span>
        ) : (
          <span key={unit}>
            Mean price per {unit}: −{most.toFixed(2)} <Ramp gradient={CHANGE_GRADIENT} /> +{most.toFixed(2)}
          </span>
        ),
      )}
      {ends.length === 0 && <span>{data.elements.length ? "No price and no use changes." : "Nothing in common to compare."}</span>}
    </span>
  );
}

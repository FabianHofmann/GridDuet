import { X } from "lucide-react";
import { useArea } from "../../core/area";
import { drawChanges, useIsDrawing, largest, nameOf, useChanges } from "../../core/changes";
import { carrierColor, css, palette, shadeGradient } from "../../core/colors";
import { useDrawnCarriers } from "../../core/drawn";
import { useCarrierColors, useFocus } from "../../core/focus";
import { useShortTime } from "../../ui/useShortTime";
import { movedCarriers } from "../../core/standout";
import type { ExplainedChanges } from "../../core/generated";
import { useStore } from "../../core/store";
import { Ramp } from "../../ui/Ramp";
import "./results.css";

const MOST_NAMES = 6;
/** Stands for the colour of any energy carrier. */
const GREY = "#5c5650";

export function Legend() {
  // The schematic keeps one scale for all energy carriers.
  const isMap = useArea((s) => s.drawing === "map");
  const results = useStore((s) => s.results);
  const moment = useStore((s) => s.moment);
  const data = useChanges((s) => s.data);
  const isChange = useIsDrawing();
  const focus = useFocus(false);
  const colorOf = useCarrierColors();
  const shortTime = useShortTime();
  const items = useStore((s) => s.items);
  const drawn = useDrawnCarriers(items);
  if (!results) return null;
  if (isChange && data) return <OfChanges data={data} />;
  const named = isMap && focus.isColored ? (focus.carriers ?? movedCarriers(items).filter((name) => !drawn || drawn.includes(name))) : [];
  // Without the other carriers of a place, such as the heat of a city, which no line shows.
  const colors = named.slice(0, MOST_NAMES).map((name) => [name, colorOf(name)] as const);
  const [only, ...others] = colors;
  /** Lines of a carrier without a colour have the usual ones. */
  const own = colors.some(([, color]) => color) ? (others.length ? carrierColor(GREY) : only![1]) : null;
  return (
    <span className="legend" data-floats>
      {own &&
        others.length > 0 &&
        colors.map(([name, color]) => (
          <span key={name} className="carrier">
            <i className="swatch" style={{ background: color ? css(color) : undefined }} /> {name}
          </span>
        ))}
      {moment ? `Loading at ${shortTime(moment.snapshot)}` : "Highest loading"}: 0 %{" "}
      <Ramp gradient={own ? shadeGradient(own) : undefined} /> 100 %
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
        <button data-agent="show_changes.draw" className="quiet icon" aria-label="Show the results again" title="Show the results again" onClick={() => drawChanges(null)}>
          <X />
        </button>
      </span>
      {ends.map(([unit, most]) =>
        unit === null ? (
          <span key="use">
            Mean use: −{Math.round(most * 100)} <Ramp gradient={palette().gradients.change} /> +{Math.round(most * 100)} points
          </span>
        ) : (
          <span key={unit}>
            Mean price per {unit}: −{most.toFixed(2)} <Ramp gradient={palette().gradients.change} /> +{most.toFixed(2)}
          </span>
        ),
      )}
      {ends.length === 0 && <span>{data.elements.length ? "No price and no use changes." : "Nothing in common to compare."}</span>}
    </span>
  );
}

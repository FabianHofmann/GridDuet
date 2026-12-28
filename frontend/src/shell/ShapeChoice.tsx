import { Hexagon, Shapes, Trash2, Upload } from "lucide-react";
import { useRef } from "react";
import { CATALOGUE, isBranch } from "../core/catalogue";
import type { ComponentType, ShapeLayer } from "../core/generated";
import { TYPE_COLORS, css, layerColor } from "../core/colors";
import { chooseShapes, createAreas, drawShapes, useShapes, type ShapeColors } from "../core/shapes";
import { act, useStore } from "../core/store";
import { useTold } from "../core/view";
import { placeBelow } from "../ui/popover";

/** Lines and links follow the shapes that stand for them, in their own colours. */
const branchOf = ({ refers_to }: ShapeLayer) => {
  const type = refers_to && refers_to in CATALOGUE ? (refers_to as ComponentType) : null;
  return type && isBranch(type) ? type : null;
};

const SOURCES = { results: "Results", inputs: "Inputs" };

/** Chooses which shapes the map draws, such as bidding zones, and their colours, and adds more. */
export function ShapeChoice({ withResults = false }: { withResults?: boolean }) {
  const shapes = useShapes(withResults);
  const hasShapes = useStore((s) => (s.session!.network.other_components.Shape ?? 0) > 0);
  const list = useRef<HTMLDivElement>(null);
  const drawn = shapes?.layers.map(({ name }) => name) ?? [];
  useTold("shapes", shapes && { layers: drawn, colors: shapes.wanted });
  // They are still loading.
  if (hasShapes && !shapes) return null;
  const { layers, choices: metrics } = shapes?.found ?? { layers: [], choices: [] };
  const { wanted, isComparing } = shapes ?? { wanted: "layer", isComparing: false };
  const choices = metrics.filter(({ source }) => !isComparing && (withResults || source === "inputs"));
  const metric = choices.find(({ key }) => key === wanted);
  const names = layers.map(({ name }) => name);
  const label = names.length > 0 && drawn.length === 0 ? "No shapes" : metric ? `Shapes: ${metric.label}` : "Shapes";
  return (
    <>
      <button
        data-agent="step"
        popoverTarget="drawn-shapes"
        aria-label={`Shapes on the map: ${label}`}
        title="Choose which areas and routes to draw, and the colours"
        className={metric || drawn.length < names.length ? "active" : ""}
        onClick={(e) => placeBelow(e.currentTarget, list.current!)}
      >
        <Shapes /> <span>{label}</span>
      </button>
      <div id="drawn-shapes" ref={list} popover="auto" className="drawn-carriers" role="group" aria-label="Shapes on the map">
        <ul>
          {layers.map((layer, i) => ({ ...layer, branch: branchOf(layer), i })).map(({ name, refers_to, total, branch, i }) => (
            <li key={name}>
              <label
                title={
                  branch
                    ? `Draw each ${branch} along its route`
                    : refers_to
                      ? `Each stands for a ${refers_to}`
                      : "They stand for nothing in the network"
                }
              >
                <input
                  data-agent="show_shapes.layers"
                  type="checkbox"
                  checked={drawn.includes(name)}
                  onChange={() =>
                    drawShapes({
                      layers: names.filter((other) => (other === name) !== drawn.includes(other)),
                    })
                  }
                />
                <i className="dot" style={{ background: css(branch ? TYPE_COLORS[branch] : layerColor(i)) }} />
                <span>{name}</span> <small>{total.toLocaleString()}</small>
              </label>
              <button
                data-agent="delete_shapes"
                className="quiet icon"
                title={`Delete the layer ${name}`}
                aria-label={`Delete the layer ${name}`}
                onClick={() => act("delete_shapes", { layer: name })}
              >
                <Trash2 />
              </button>
            </li>
          ))}
        </ul>
        {shapes ? (
          <label>
            Colour
            <select
              data-agent="show_shapes.colors"
              value={wanted}
              onChange={(e) => drawShapes({ colors: e.target.value as ShapeColors })}
            >
              <option value="layer">One for each layer</option>
              <option value="shape">One for each shape</option>
              {(["results", "inputs"] as const).flatMap((source) =>
                [...Map.groupBy(choices.filter((choice) => choice.source === source), ({ theme }) => theme)].map(
                  ([theme, found]) => (
                    <optgroup key={`${source} ${theme}`} label={`${SOURCES[source]}: ${theme}`}>
                      {found.map(({ key, label }) => (
                        <option key={key} value={key}>
                          {label}
                        </option>
                      ))}
                    </optgroup>
                  ),
                ),
              )}
            </select>
          </label>
        ) : (
          <p className="muted">Areas such as countries or bidding zones, from a GeoJSON file or around the buses.</p>
        )}
        <button
          data-agent="import_shapes"
          onClick={() => {
            list.current?.hidePopover();
            void chooseShapes();
          }}
        >
          <Upload /> Import …
        </button>
        <button
          data-agent="create_areas"
          onClick={() => {
            list.current?.hidePopover();
            createAreas();
          }}
        >
          <Hexagon /> Around the buses …
        </button>
      </div>
    </>
  );
}

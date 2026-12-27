import { Shapes } from "lucide-react";
import { useRef } from "react";
import { css, layerColor } from "../core/colors";
import { drawShapes, useShapes, type ShapeColors } from "../core/shapes";
import { useTold } from "../core/view";
import { placeBelow } from "./popover";

const SOURCES = { results: "Results", inputs: "Inputs" };

/** Chooses which shapes the map draws, such as bidding zones, and their colours. */
export function ShapeChoice({ withResults = false }: { withResults?: boolean }) {
  const shapes = useShapes(withResults);
  const list = useRef<HTMLDivElement>(null);
  const drawn = shapes?.layers.map(({ name }) => name) ?? [];
  useTold("shapes", shapes && { layers: drawn, colors: shapes.wanted });
  if (!shapes) return null;
  const { found, wanted, isComparing } = shapes;
  const choices = found.choices.filter(({ source }) => !isComparing && (withResults || source === "inputs"));
  const metric = choices.find(({ key }) => key === wanted);
  const names = found.layers.map(({ name }) => name);
  const label = drawn.length === 0 ? "No shapes" : metric ? `Shapes: ${metric.label}` : "Shapes";
  return (
    <>
      <button
        data-agent="step"
        popoverTarget="drawn-shapes"
        aria-label={`Shapes on the map: ${label}`}
        title="Choose which areas to draw, and their colours"
        className={metric || drawn.length < names.length ? "active" : ""}
        onClick={(e) => placeBelow(e.currentTarget, list.current!)}
      >
        <Shapes /> <span>{label}</span>
      </button>
      <div id="drawn-shapes" ref={list} popover="auto" className="drawn-carriers" role="group" aria-label="Shapes on the map">
        <ul>
          {found.layers.map(({ name, refers_to, total }, i) => (
            <li key={name}>
              <label title={refers_to ? `Each stands for a ${refers_to}` : "They stand for nothing in the network"}>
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
                <i className="dot" style={{ background: css(layerColor(i)) }} />
                <span>{name}</span> <small>{total.toLocaleString()}</small>
              </label>
            </li>
          ))}
        </ul>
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
      </div>
    </>
  );
}

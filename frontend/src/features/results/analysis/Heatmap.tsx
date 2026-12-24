import { useEffect, useMemo, useRef } from "react";
import type { DayPattern } from "../../../core/generated";
import { number, scaleOf, show } from "./numbers";
import type { OnTip } from "./parts";

type Rgb = readonly [number, number, number];
const LIGHT: Rgb = [252, 238, 224];
const DARK: Rgb = [125, 42, 18];
const WARM: Rgb = [194, 73, 29];
const COLD: Rgb = [27, 100, 190];
const MIDDLE: Rgb = [239, 239, 239];

const between = (a: Rgb, b: Rgb, share: number) =>
  a.map((from, i) => Math.round(from + (b[i]! - from) * share)) as unknown as Rgb;

/** Light to dark, or two colours with grey at zero if values have both signs. */
function painter(low: number, high: number) {
  if (low < 0 && high > 0) {
    const most = Math.max(-low, high);
    return (v: number) => between(MIDDLE, v < 0 ? COLD : WARM, Math.abs(v) / most);
  }
  const span = high - low || 1;
  // Dark is much, also for withdrawals, which are negative.
  return (v: number) => between(LIGHT, DARK, (high <= 0 ? high - v : v - low) / span);
}
const css = (color: Rgb) => `rgb(${color.join(" ")})`;

/** The times of the day from top to bottom, and the days from left to right. */
export function Heatmap({ data, label, onTip }: { data: DayPattern; label: string; onTip: OnTip }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const grid = useMemo(() => data.values.map((row) => row.map(number)), [data]);
  const { low, high } = useMemo(() => {
    const known = grid.flat().filter((v) => v !== null);
    return {
      low: known.reduce((a, b) => Math.min(a, b), Infinity),
      high: known.reduce((a, b) => Math.max(a, b), -Infinity),
    };
  }, [grid]);
  const { factor, unit } = scaleOf([low, high], data.unit);
  const paint = painter(low, high);
  const [rows, columns] = [data.hours.length, data.days.length];

  useEffect(() => {
    const context = canvas.current?.getContext("2d");
    if (!context || rows === 0) return;
    const image = context.createImageData(columns, rows);
    grid.forEach((row, y) =>
      row.forEach((value, x) => {
        if (value === null) return;
        image.data.set([...paint(value), 255], (y * columns + x) * 4);
      }),
    );
    context.putImageData(image, 0, 0);
  }, [grid]);

  if (rows === 0 || low === Infinity) return <p className="muted">There are no values to show.</p>;
  const every = Math.max(1, Math.ceil(rows / 8));
  const dates = [0, 1, 2, 3, 4].map((i) => Math.round((i / 4) * (columns - 1)));
  const steps = Array.from({ length: 9 }, (_, i) => css(paint(low + ((high - low) * i) / 8)));
  return (
    <div className="heatmap">
      <div className="heatmap-hours" aria-hidden>
        {data.hours.map((hour, i) =>
          i % every === 0 ? (
            <span key={hour} style={{ top: `${((i + 0.5) / rows) * 100}%` }}>
              {hour}
            </span>
          ) : null,
        )}
      </div>
      <canvas
        ref={canvas}
        width={columns}
        height={rows}
        role="img"
        aria-label={`${data.label} of ${label} by day and time`}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const clamp = (at: number, count: number) =>
            Math.min(count - 1, Math.max(0, Math.floor(at * count)));
          const column = clamp((e.clientX - box.left) / box.width, columns);
          const row = clamp((e.clientY - box.top) / box.height, rows);
          const value = grid[row]![column] ?? null;
          onTip(e, {
            title: `${data.days[column]} ${data.hours[row]}`,
            rows: [
              {
                color: value === null ? "transparent" : css(paint(value)),
                label,
                value: `${show(value, factor)} ${unit}`,
              },
            ],
          });
        }}
        onPointerLeave={() => onTip(null)}
      />
      <div className="heatmap-days" aria-hidden>
        {[...new Set(dates)].map((at) => (
          <span key={at}>{data.days[at]}</span>
        ))}
      </div>
      <p className="heatmap-scale">
        {show(low, factor)}{" "}
        <i style={{ background: `linear-gradient(90deg, ${steps.join(", ")})` }} />{" "}
        {show(high, factor)} {unit}
      </p>
    </div>
  );
}

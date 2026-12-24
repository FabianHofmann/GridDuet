import { useState, type PointerEvent } from "react";
import "./LineChart.css";

const WIDTH = 440;
const HEIGHT = 150;
const LEFT = 52;
const RIGHT = 10;
const TOP = 10;
const BOTTOM = 22;

interface Props {
  title: string;
  unit: string;
  labels: string[];
  values: number[];
}

function ticks(low: number, high: number): number[] {
  const rough = (high - low) / 3;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= rough)!;
  const first = Math.floor(low / step);
  const last = Math.ceil(high / step);
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step);
}

export function LineChart({ title, unit, labels, values }: Props) {
  const [hover, setHover] = useState<number | null>(null);
  const low = values.reduce((a, b) => Math.min(a, b), 0);
  const high = values.reduce((a, b) => Math.max(a, b), low + 1e-9);
  const marks = ticks(low, high - low < 1e-6 ? low + 1 : high);
  const [bottom, top] = [marks[0]!, marks.at(-1)!];
  const x = (i: number) =>
    LEFT + (i / Math.max(1, values.length - 1)) * (WIDTH - LEFT - RIGHT);
  const y = (v: number) => TOP + ((top - v) / (top - bottom)) * (HEIGHT - TOP - BOTTOM);
  const time = (i: number) => {
    const [, date, clock] = /^\d{4}-(\d\d-\d\d)T(\d\d:\d\d)/.exec(labels[i]!) ?? [];
    return date ? `${date} ${clock}` : labels[i]!;
  };
  const text = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 2 });

  const move = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const at = ((event.clientX - box.left) / box.width) * WIDTH;
    const share = (at - LEFT) / (WIDTH - LEFT - RIGHT);
    const index = Math.round(share * (values.length - 1));
    setHover(Math.min(values.length - 1, Math.max(0, index)));
  };

  return (
    <figure>
      <figcaption>
        {title}, {unit}
        <span className="readout">
          {hover !== null && `${time(hover)}: ${text(values[hover]!)}`}
        </span>
      </figcaption>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${title}, ${unit}`}
        onPointerMove={move}
        onPointerLeave={() => setHover(null)}
      >
        {marks.map((mark) => (
          <g key={mark}>
            <line className="grid" x1={LEFT} x2={WIDTH - RIGHT} y1={y(mark)} y2={y(mark)} />
            <text x={LEFT - 6} y={y(mark) + 4} textAnchor="end">
              {text(mark)}
            </text>
          </g>
        ))}
        <text x={LEFT} y={HEIGHT - 5}>
          {time(0)}
        </text>
        <text x={WIDTH - RIGHT} y={HEIGHT - 5} textAnchor="end">
          {time(values.length - 1)}
        </text>
        <polyline className="series" points={values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} />
        {hover !== null && (
          <>
            <line className="cursor" x1={x(hover)} x2={x(hover)} y1={TOP} y2={HEIGHT - BOTTOM} />
            <circle cx={x(hover)} cy={y(values[hover]!)} r={4} />
          </>
        )}
      </svg>
      <details>
        <summary>Values</summary>
        <table>
          <tbody>
            {values.map((value, i) => (
              <tr key={i}>
                <td>{time(i)}</td>
                <td className="number">{text(value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

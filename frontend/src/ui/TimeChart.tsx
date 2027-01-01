import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { visible } from "../core/colors";
import { useShortTime } from "./useShortTime";
import { shortEnds, ticks } from "./scale";
import "./TimeChart.css";

const LEFT = 50;
const RIGHT = 12;
const TOP = 8;
const BOTTOM = 20;
/** So many pixels are between two points of an area with an outline, or more. */
const OUTLINED = 4;

export interface Area {
  /** Tells areas with the same key apart. */
  id?: string;
  key: string;
  color: string;
  values: number[];
}

interface Props {
  title: string;
  height: number;
  labels: string[];
  /** Stacked. Negative values stack below zero. */
  areas?: Area[];
  line?: number[];
  /** The lowest and highest value of all charts beside this one, to share an axis. */
  range?: [number, number];
  /** The area to point out. */
  focus?: string | null;
  hover: number | null;
  onHover: (index: number | null) => void;
  /** A marked point in time. */
  cursor: number | null;
  onPick?: (index: number) => void;
}

function stack(areas: Area[], length: number) {
  const above = new Array<number>(length).fill(0);
  const below = new Array<number>(length).fill(0);
  const band = (side: number[], values: number[]) =>
    values.map((value, i) => {
      const from = side[i]!;
      side[i] = from + value;
      return [from, side[i]!] as const;
    });
  // An area that changes its sign, like a battery, has a part on each side of zero.
  const bands = areas.flatMap(({ id = "", key, color, values }) =>
    [
      { side: above, part: values.map((v) => Math.max(0, v)) },
      { side: below, part: values.map((v) => Math.min(0, v)) },
    ]
      .filter(({ part }) => part.some((v) => v !== 0))
      .map(({ side, part }) => ({
        id: `${id} ${key} ${side === above ? "above" : "below"}`,
        key,
        color,
        edges: band(side, part),
      })),
  );
  return { bands, above, below };
}

/** The lowest and highest value of stacked areas. */
export function rangeOf(areas: Area[], length: number): [number, number] {
  const { above, below } = stack(areas, length);
  return [below.reduce((a, b) => Math.min(a, b), 0), above.reduce((a, b) => Math.max(a, b), 0)];
}

/** Stacked areas and a line over time, as wide as the space allows. */
export function TimeChart(props: Props) {
  const { title, height, labels, areas = [], line, range, focus, hover, cursor } = props;
  const box = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(600);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const shortTime = useShortTime(labels);
  const count = labels.length;
  const { bands, marks } = useMemo(() => {
    const { bands, above, below } = stack(areas, count);
    const all = [...above, ...below, ...(line ?? []), ...(range ?? [])];
    const low = all.reduce((a, b) => Math.min(a, b), 0);
    const high = all.reduce((a, b) => Math.max(a, b), 0);
    return { bands, marks: ticks(low, high - low < 1e-6 ? low + 1 : high, height < 90 ? 1 : height < 300 ? 3 : 5) };
  }, [areas, line, count, height, range?.[0], range?.[1]]);

  const [bottom, top] = [marks[0]!, marks.at(-1)!];
  const x = (i: number) => LEFT + (i / Math.max(1, count - 1)) * (width - LEFT - RIGHT);
  const y = (v: number) => TOP + ((top - v) / (top - bottom)) * (height - TOP - BOTTOM);
  const path = (values: number[], backwards = false) => {
    const points = values.map((value, i) => `${x(i)},${y(value)}`);
    // A single value fills the whole width.
    if (count === 1) points.push(`${width - RIGHT},${y(values[0]!)}`);
    return (backwards ? points.reverse() : points).join(" ");
  };

  const ends = shortEnds(shortTime(labels[0]!), shortTime(labels.at(-1)!), width - LEFT - RIGHT);

  const indexAt = (event: PointerEvent<SVGSVGElement>) => {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left;
    const index = Math.round(((left - LEFT) / (width - LEFT - RIGHT)) * (count - 1));
    return Math.min(count - 1, Math.max(0, index));
  };

  return (
    <svg
      data-agent="show_overview.snapshot show_statistics.snapshot"
      ref={box}
      className="time-chart"
      height={height}
      role="img"
      aria-label={title}
      onPointerMove={(e) => props.onHover(indexAt(e))}
      onPointerLeave={() => props.onHover(null)}
      onPointerUp={(e) => props.onPick?.(indexAt(e))}
    >
      {marks.map((mark) => (
        <g key={mark}>
          <line
            className={mark === 0 ? "zero" : "grid"}
            x1={LEFT}
            x2={width - RIGHT}
            y1={y(mark)}
            y2={y(mark)}
          />
          <text x={LEFT - 6} y={y(mark) + 4} textAnchor="end">
            {mark.toLocaleString(undefined, { maximumFractionDigits: 2 })}
          </text>
        </g>
      ))}
      {bands.map(({ id, key, color, edges }) => (
        <polygon
          key={id}
          className="area"
          fill={visible(color)}
          data-dimmed={focus != null && focus !== key}
          // Between points this close, the outlines would cover thin areas.
          data-dense={x(1) - x(0) < OUTLINED}
          points={`${path(edges.map(([, to]) => to))} ${path(
            edges.map(([from]) => from),
            true,
          )}`}
        />
      ))}
      {line && <polyline className="line" points={path(line)} />}
      {cursor !== null && (
        <line className="cursor" x1={x(cursor)} x2={x(cursor)} y1={TOP} y2={height - BOTTOM} />
      )}
      {hover !== null && (
        <line className="hover" x1={x(hover)} x2={x(hover)} y1={TOP} y2={height - BOTTOM} />
      )}
      <text x={LEFT} y={height - 5}>
        {ends[0]}
      </text>
      <text x={width - RIGHT} y={height - 5} textAnchor="end">
        {ends[1]}
      </text>
    </svg>
  );
}

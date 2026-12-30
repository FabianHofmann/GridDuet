import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { visible } from "../../../core/colors";
import { format, shortEnds, ticks } from "../../../ui/scale";
import "../../../ui/TimeChart.css";

const LEFT = 50;
const RIGHT = 12;
const TOP = 8;
const BOTTOM = 20;

interface Props {
  title: string;
  height: number;
  /** `id` tells lines with the same key apart. */
  lines: { id: string; key: string; color: string; values: (number | null)[] }[];
  /** The lowest and highest value of all charts beside this one, to share an axis. */
  range?: [number, number];
  /** What stands at the left and the right end. */
  ends: [string, string];
  focus: string | null;
  hover: number | null;
  onHover: (index: number | null, event: PointerEvent | null) => void;
  /** A marked position. */
  cursor?: number | null;
  onPick?: (index: number) => void;
}

/** Several lines that share both axes. They have a gap where a value is unknown. */
export function LinesChart(props: Props) {
  const { title, height, lines, range, ends, focus, hover, onHover, cursor = null, onPick } = props;
  const box = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(600);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);
  const marks = useMemo(() => {
    let [low, high] = range ?? [0, 0];
    for (const { values } of lines)
      for (const value of values) {
        low = Math.min(low, value ?? 0);
        high = Math.max(high, value ?? 0);
      }
    return ticks(low, high - low < 1e-6 ? low + 1 : high, 4);
  }, [lines, range?.[0], range?.[1]]);
  const count = lines[0]?.values.length ?? 0;
  const [bottom, top] = [marks[0]!, marks.at(-1)!];
  const x = (i: number) => LEFT + (i / Math.max(1, count - 1)) * (width - LEFT - RIGHT);
  const y = (v: number) => TOP + ((top - v) / (top - bottom)) * (height - TOP - BOTTOM);
  const path = (values: (number | null)[]) => {
    let isOpen = false;
    const steps = values.map((value, i) => {
      if (value === null) {
        isOpen = false;
        return "";
      }
      const step = `${isOpen ? "L" : "M"}${x(i).toFixed(1)} ${y(value).toFixed(1)}`;
      isOpen = true;
      return step;
    });
    // One value holds for the whole width.
    if (count === 1 && isOpen) steps.push(`H${width - RIGHT}`);
    return steps.join("");
  };
  const [first, last] = shortEnds(...ends, width - LEFT - RIGHT);
  const indexAt = (event: PointerEvent<SVGSVGElement>) => {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left;
    const index = Math.round(((left - LEFT) / (width - LEFT - RIGHT)) * (count - 1));
    return Math.min(count - 1, Math.max(0, index));
  };
  const upright = (at: number, name: string) => (
    <line className={name} x1={x(at)} x2={x(at)} y1={TOP} y2={height - BOTTOM} />
  );

  return (
    <svg
      data-agent="show_statistics.snapshot"
      ref={box}
      className="time-chart lines"
      height={height}
      role="img"
      aria-label={title}
      style={onPick ? undefined : { cursor: "default" }}
      onPointerMove={(e) => onHover(indexAt(e), e)}
      onPointerLeave={() => onHover(null, null)}
      onPointerUp={(e) => onPick?.(indexAt(e))}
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
            {format(mark, Number.isInteger(mark) ? 0 : 2)}
          </text>
        </g>
      ))}
      {lines.map(({ id, key, color, values }) => (
        <path
          key={id}
          className="line"
          style={{ stroke: visible(color) }}
          data-dimmed={focus !== null && focus !== key}
          d={path(values)}
        />
      ))}
      {cursor !== null && upright(cursor, "cursor")}
      {hover !== null && upright(hover, "hover")}
      <text x={LEFT} y={height - 5}>
        {first}
      </text>
      <text x={width - RIGHT} y={height - 5} textAnchor="end">
        {last}
      </text>
    </svg>
  );
}

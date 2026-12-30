import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { visible } from "../../../core/colors";
import type { ShownCases, SweepInfo } from "../../../core/generated";
import { isAmong, useMarks } from "../../../core/marks";
import { formatShort, ticks } from "../../../ui/scale";
import "../../../ui/TimeChart.css";
import { useResult } from "../useResult";
import type { ChartFilter } from "./AnalysisPanel";
import { number, scaleOf, show } from "./numbers";
import { AddedUp, Key, NOTHING, Notes, OtherUnits, RelativeTo, useEmpty, type OnPick, type OnTip } from "./parts";
import { questionOf, type Resolved } from "./state";

const LEFT = 56;
const RIGHT = 20;
const TOP = 12;
const BOTTOM = 46;
/** Between the ends of the axis and the first and the last value. */
const INSIDE = 18;
/** About the width of a character below the chart. */
const CHARACTER = 6.5;

interface Props {
  setup: Resolved;
  filter: ChartFilter;
  cases: ShownCases;
  sensitivity: SweepInfo;
  /** What a click on a point does. Nothing if the runs may be gone. */
  onRun?: (name: string) => void;
  onPick: OnPick;
  onTip: OnTip;
  onEmpty: (isEmpty: boolean) => void;
}

/** A line for each group, over the value that was varied. */
export function RunsView({ setup, filter, cases, sensitivity, onRun, onPick, onTip, onEmpty }: Props) {
  const { data, isCurrent } = useResult("get_analysis", {
    ...questionOf(setup, filter.components, cases),
    split_by: null,
    in_groups: filter.in_groups,
  });
  const [focus, setFocus] = useState<string | null>(null);
  const marks = useMarks();
  const isEmpty = data?.groups.length === 0;
  useEmpty(Boolean(isEmpty && isCurrent), onEmpty);
  if (!data) return null;
  const runs = sensitivity.runs.filter(({ name, status }) => status === "failed" || cases.runs.includes(name));
  const raw = [...Map.groupBy(data.groups, ({ key }) => key)].map(([key, groups]) => ({
    key,
    label: groups[0]!.label,
    color: groups[0]!.color,
    values: runs.map(({ name, status }) => {
      if (status !== "solved") return null;
      const group = groups.find((one) => one.case === name);
      // What is subtracted differs in nothing from itself.
      if (!group) return data.relative_to === name ? 0 : null;
      return number(group.total) ?? (data.is_sum ? 0 : null);
    }),
  }));
  const { factor, unit } = scaleOf(raw.flatMap(({ values }) => values), data.unit);
  const lines = raw.map((line) => ({
    ...line,
    values: line.values.map((value) => (value === null || !Number.isFinite(value) ? null : value / factor)),
  }));
  const isNet = data.metric === "energy_balance";
  return (
    <div className="analysis-chart" data-waiting={!isCurrent}>
      <header>
        <h2>{data.label}</h2>
        <RelativeTo name={data.relative_to} />
        <span className="muted">
          {unit && `${unit} `}for each value of {sensitivity.title}{onRun && ". Click a point to show that run"}
        </span>
        {sensitivity.outdated && <span className="warning">The network has changed since these runs</span>}
        {isNet && <span className="muted">Supply minus withdrawal</span>}
        {setup.metric.note && <span className="muted">({setup.metric.note})</span>}
        <Notes notes={data.notes} />
        <OtherUnits units={data.other_units} />
        <AddedUp data={data} by={[setup.groupBy, null]} />
        {data.left_out > 0 && <span className="muted">“Other” sums up the {data.left_out} smallest groups</span>}
      </header>
      {isEmpty ? (
        <p className="muted">{data.relative_to !== null ? "No difference." : !filter.components && NOTHING}</p>
      ) : (
        <div className="analysis-body">
          <Chart title={`${data.label} over ${sensitivity.title}`} lines={lines} runs={runs} sensitivity={sensitivity} unit={unit} focus={focus} onRun={onRun} onTip={onTip} />
          <Key
            title="Group"
            unit=""
            hint="Select its components"
            entries={raw.map(({ key, label, color }) => ({ key, label, color, value: "" }))}
            marked={raw.map(({ key }) => key).filter((key) => isAmong(marks, [[setup.groupBy, key]]))}
            onFocus={setFocus}
            onPick={(key, add) => onPick(key, null, add)}
          />
        </div>
      )}
    </div>
  );
}

function Chart(props: {
  title: string;
  lines: { key: string; label: string; color: string; values: (number | null)[] }[];
  runs: SweepInfo["runs"];
  sensitivity: SweepInfo;
  unit: string;
  focus: string | null;
  onRun?: (name: string) => void;
  onTip: OnTip;
}) {
  const { title, lines, runs, sensitivity, unit, focus, onRun, onTip } = props;
  const box = useRef<HTMLDivElement>(null);
  const [[width, height], setSize] = useState([600, 300]);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize([entry!.contentRect.width, Math.max(180, entry!.contentRect.height)]));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);
  const known = lines.flatMap(({ values }) => values).filter((value) => value !== null);
  const [low, high] = [Math.min(0, ...known), Math.max(0, ...known)];
  const marks = ticks(low, high - low < 1e-6 ? low + 1 : high, 5);
  const [bottom, top] = [marks[0]!, marks.at(-1)!];
  const values = runs.map(({ value }) => value);
  const [first, last] = [values[0]!, values.at(-1)!];
  // As it was asked for: from high to low, if the first value is the largest.
  const [from, to] = first <= last ? [Math.min(...values), Math.max(...values)] : [Math.max(...values), Math.min(...values)];
  const [start, end] = [LEFT + INSIDE, width - RIGHT - INSIDE];
  const x = (value: number) => (to === from ? (start + end) / 2 : start + ((value - from) / (to - from)) * (end - start));
  const y = (value: number) => TOP + ((top - value) / (top - bottom)) * (height - TOP - BOTTOM);
  const order = runs.map((_, i) => i).sort((a, b) => x(values[a]!) - x(values[b]!));
  /** Names that would overlap with the one before are left out. */
  let taken = -Infinity;
  const named = order.filter((i) => {
    const half = (runs[i]!.name.length * CHARACTER) / 2;
    if (x(values[i]!) - half < taken + 6) return false;
    taken = x(values[i]!) + half;
    return true;
  });
  const path = (line: (number | null)[]) => {
    let isOpen = false;
    return order
      .map((i) => {
        const value = line[i]!;
        // A run without a solution leaves a gap.
        if (value === null) {
          isOpen = false;
          return "";
        }
        const step = `${isOpen ? "L" : "M"}${x(values[i]!).toFixed(1)} ${y(value).toFixed(1)}`;
        isOpen = true;
        return step;
      })
      .join("");
  };
  const now = sensitivity.outdated ? undefined : runs.find(({ name }) => name === sensitivity.now);
  const axis = [sensitivity.title, sensitivity.unit].filter(Boolean).join(", ") + (sensitivity.change === "set" ? "" : `, compared with ${sensitivity.outdated ? "the value then" : "now"}`);

  return (
    <div className="fill" ref={box}>
      <div>
        <svg width={width} height={height} className="time-chart lines runs" data-fixed={!onRun} role="group" aria-label={title}>
          {marks.map((mark) => (
            <g key={mark}>
              <line className={mark === 0 ? "zero" : "grid"} x1={LEFT} x2={width - RIGHT} y1={y(mark)} y2={y(mark)} />
              <text x={LEFT - 8} y={y(mark) + 4} textAnchor="end">
                {formatShort(mark)}
              </text>
            </g>
          ))}
          {runs
            .filter(({ status }) => status === "failed")
            .map(({ name, value, message }) => (
              <g key={name} className="without">
                <title>{message}</title>
                <rect x={x(value) - 12} y={TOP} width={24} height={height - TOP - BOTTOM} />
                <text transform={`translate(${x(value) + 4} ${(TOP + height - BOTTOM) / 2}) rotate(-90)`} textAnchor="middle">
                  no solution
                </text>
              </g>
            ))}
          {now && (
            <g className="now">
              <line x1={x(now.value)} x2={x(now.value)} y1={TOP} y2={height - BOTTOM} />
              <text x={x(now.value) + (x(now.value) > width - 60 ? -6 : 6)} y={TOP + 10} textAnchor={x(now.value) > width - 60 ? "end" : "start"}>
                now
              </text>
            </g>
          )}
          {lines.map(({ key, color, values: line }) => (
            <path key={key} className="line" style={{ stroke: visible(color) }} data-dimmed={focus !== null && focus !== key} d={path(line)} />
          ))}
          {lines.map(({ key, label, color, values: line }) =>
            line.map((value, i) => {
              const { name } = runs[i]!;
              return (
                value !== null && (
                  <circle
                    data-agent="show_cases.runs"
                    key={`${key} ${name}`}
                    className="point"
                    role={onRun ? "button" : "img"}
                    tabIndex={-1}
                    aria-label={`${label}, ${name}: ${show(value)} ${unit}`}
                    cx={x(values[i]!)}
                    cy={y(value)}
                    r={5}
                    style={{ fill: visible(color) }}
                    data-dimmed={focus !== null && focus !== key}
                    onPointerMove={(e) =>
                      onTip(e, {
                        title: `${sensitivity.title} ${name}`,
                        rows: lines.map((one) => ({ color: one.color, label: one.label, value: `${show(one.values[i]!)} ${unit}` })),
                      })
                    }
                    onPointerLeave={() => onTip(null)}
                    onClick={() => onRun?.(name)}
                    onKeyDown={(e: KeyboardEvent) => e.key === "Enter" && onRun?.(name)}
                  />
                )
              );
            }),
          )}
          {named.map((i) => (
            <text key={runs[i]!.name} x={x(values[i]!)} y={height - BOTTOM + 18} textAnchor="middle">
              {runs[i]!.name}
            </text>
          ))}
          <text x={(LEFT + width - RIGHT) / 2} y={height - 6} textAnchor="middle">
            {axis}
          </text>
        </svg>
      </div>
    </div>
  );
}

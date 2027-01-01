import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { visible } from "../../../core/colors";
import type { CaseYear, ShownCases } from "../../../core/generated";
import { isAmong, useMarks } from "../../../core/marks";
import { formatShort, ticks } from "../../../ui/scale";
import "../../../ui/TimeChart.css";
import { useResult } from "../useResult";
import type { ChartFilter } from "./AnalysisPanel";
import { scaleOf, show } from "./numbers";
import { AddedUp, Key, NOTHING, Notes, OtherUnits, useEmpty, type OnPick, type OnTip } from "./parts";
import { questionOf, type Resolved } from "./state";
import { panelsOf, PATHWAY, type YearPanel } from "./years";

const [LEFT, RIGHT, TOP, BOTTOM] = [56, 16, 12, 26];
/** Between the ends of the axis and the first and the last year. */
const INSIDE = 18;
/** About the width of a year below the chart. */
const YEAR = 34;
/** Panels are not smaller than this. */
const [LEAST_WIDTH, LEAST_HEIGHT] = [200, 170];
/** In a report, where the page has no height of its own. */
const FIXED_HEIGHT = 270;
const GAP = 16;
const HEADING = 22;

interface Props {
  setup: Resolved;
  filter: ChartFilter;
  cases: ShownCases;
  isFixed: boolean;
  /** What a click on a point does. Nothing if the networks may be gone. */
  onYear?: (place: CaseYear) => void;
  onPick: OnPick;
  onTip: OnTip;
  onEmpty: (isEmpty: boolean) => void;
}

/** A line for each pathway over the years, or a panel for each with its technologies. */
export function YearsView({ setup, filter, cases, isFixed, onYear, onPick, onTip, onEmpty }: Props) {
  const { data, isCurrent } = useResult("get_analysis", {
    ...questionOf(setup, filter.components, cases),
    in_groups: filter.in_groups,
  });
  const [focus, setFocus] = useState<string | null>(null);
  const marks = useMarks();
  const isEmpty = data?.groups.length === 0;
  useEmpty(Boolean(isEmpty && isCurrent), onEmpty);
  if (!data) return null;
  const byPathway = setup.groupBy === PATHWAY;
  const raw = panelsOf(data, byPathway);
  const { factor, unit } = scaleOf(raw.flatMap(({ lines }) => lines.flatMap(({ points }) => points.map(({ value }) => value))), data);
  const panels = raw.map(({ pathway, lines }) => ({
    pathway,
    lines: lines.map((line) => ({
      ...line,
      points: line.points.map(({ place, value }) => ({ place, value: value === null || !Number.isFinite(value) ? null : value / factor })),
    })),
  }));
  const entries = [...new Map(raw.flatMap(({ lines }) => lines).map(({ key, label, color }) => [key, { key, label, color, value: "" }])).values()];
  return (
    <div className="analysis-chart" data-waiting={!isCurrent}>
      <header>
        <h2>{data.label}</h2>
        <span className="muted">
          {unit && `${unit} `}in each year{onYear && ". Click a point to show that year"}
        </span>
        {data.metric === "energy_balance" && <span className="muted">Supply minus withdrawal</span>}
        {setup.metric.note && <span className="muted">({setup.metric.note})</span>}
        <Notes notes={data.notes} />
        <OtherUnits units={data.other_units} />
        <AddedUp data={data} by={[setup.groupBy, null]} />
        {data.left_out > 0 && <span className="muted">“Other” sums up the {data.left_out} smallest groups</span>}
      </header>
      {isEmpty ? (
        <p className="muted">{!filter.components && NOTHING}</p>
      ) : (
        <div className="analysis-body">
          <Panels title={`${data.label} over the years`} panels={panels} unit={unit} focus={focus} isFixed={isFixed} onYear={onYear} onTip={onTip} />
          {byPathway ? (
            <table className="analysis-key">
              <thead>
                <tr>
                  <th>Pathway</th>
                </tr>
              </thead>
              <tbody onPointerLeave={() => setFocus(null)}>
                {entries.map(({ key, label, color }) => (
                  <tr key={key} onPointerEnter={() => setFocus(key)}>
                    <td>
                      <i className="dot" style={{ background: visible(color) }} /> {label}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <Key
              title="Group"
              unit=""
              hint="Select its components"
              entries={entries}
              marked={entries.map(({ key }) => key).filter((key) => isAmong(marks, [[setup.groupBy, key]]))}
              onFocus={setFocus}
              onPick={(key, add) => onPick(key, null, add)}
            />
          )}
        </div>
      )}
    </div>
  );
}

interface PanelsProps {
  title: string;
  panels: YearPanel[];
  unit: string;
  focus: string | null;
  isFixed: boolean;
  onYear?: (place: CaseYear) => void;
  onTip: OnTip;
}

/** All panels have the same axes, so that they can be compared. */
function Panels({ title, panels, isFixed, ...rest }: PanelsProps) {
  const box = useRef<HTMLDivElement>(null);
  const [[width, height], setSize] = useState([600, 300]);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize([entry!.contentRect.width, entry!.contentRect.height]));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);
  const columns = Math.max(1, Math.min(panels.length, Math.floor((width + GAP) / (LEAST_WIDTH + GAP))));
  const rows = Math.ceil(panels.length / columns);
  const heading = panels.length > 1 ? HEADING : 0;
  const room = isFixed ? FIXED_HEIGHT : Math.floor((height - GAP * (rows - 1)) / rows) - heading;
  const size = { width: Math.floor((width - GAP * (columns - 1)) / columns), height: Math.max(LEAST_HEIGHT, room) };
  const points = panels.flatMap(({ lines }) => lines.flatMap((line) => line.points));
  const known = points.flatMap(({ value }) => value ?? []);
  const [low, high] = [Math.min(0, ...known), Math.max(0, ...known)];
  const marks = ticks(low, high - low < 1e-6 ? low + 1 : high, 5);
  const years = [...new Set(points.map(({ place }) => place.year))].sort((a, b) => a - b);
  return (
    <div className="year-panels" ref={box} data-fixed={isFixed}>
      <div style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gap: GAP }}>
        {panels.map((panel) => (
          <div key={panel.pathway ?? ""} className="year-panel">
            {heading > 0 && <strong>{panel.pathway}</strong>}
            <Panel title={panel.pathway ? `${title}, ${panel.pathway}` : title} panel={panel} marks={marks} years={years} {...size} {...rest} />
          </div>
        ))}
      </div>
    </div>
  );
}

function Panel(props: Omit<PanelsProps, "panels" | "isFixed"> & { panel: YearPanel; marks: number[]; years: number[]; width: number; height: number }) {
  const { title, panel, marks, years, width, height, unit, focus, onYear, onTip } = props;
  const { lines } = panel;
  const [bottom, top] = [marks[0]!, marks.at(-1)!];
  const [from, to] = [years[0]!, years.at(-1)!];
  const [start, end] = [LEFT + INSIDE, Math.max(LEFT + INSIDE + 1, width - RIGHT - INSIDE)];
  const x = (year: number) => (to === from ? (start + end) / 2 : start + ((year - from) / (to - from)) * (end - start));
  const y = (value: number) => TOP + ((top - value) / (top - bottom)) * (height - TOP - BOTTOM);
  /** Years that would overlap with the one before are left out. */
  let taken = -Infinity;
  const named = years.filter((year) => {
    if (x(year) - taken < YEAR) return false;
    taken = x(year);
    return true;
  });
  const path = (points: YearPanel["lines"][number]["points"]) => {
    let isOpen = false;
    return points
      .map(({ place, value }) => {
        // A year without a value leaves a gap.
        if (value === null) {
          isOpen = false;
          return "";
        }
        const step = `${isOpen ? "L" : "M"}${x(place.year).toFixed(1)} ${y(value).toFixed(1)}`;
        isOpen = true;
        return step;
      })
      .join("");
  };
  const tipOf = (year: number) => ({
    title: [panel.pathway, year].filter(Boolean).join(", "),
    rows: lines.flatMap(({ label, color, points }) => {
      const value = points.find(({ place }) => place.year === year)?.value ?? null;
      return value === null ? [] : [{ color, label, value: `${show(value)} ${unit}` }];
    }),
  });
  return (
    <svg width={width} height={height} className="time-chart lines runs" data-fixed={!onYear} role="group" aria-label={title}>
      {marks.map((mark) => (
        <g key={mark}>
          <line className={mark === 0 ? "zero" : "grid"} x1={LEFT} x2={width - RIGHT} y1={y(mark)} y2={y(mark)} />
          <text x={LEFT - 8} y={y(mark) + 4} textAnchor="end">
            {formatShort(mark)}
          </text>
        </g>
      ))}
      {lines.map(({ key, color, points }) => (
        <path key={key} className="line" style={{ stroke: visible(color) }} data-dimmed={focus !== null && focus !== key} d={path(points)} />
      ))}
      {lines.map(({ key, label, color, points }) =>
        points.map(
          ({ place, value }) =>
            value !== null && (
              <circle
                data-agent="show_cases.networks show_cases.periods"
                key={`${key} ${place.case}`}
                className="point"
                role={onYear ? "button" : "img"}
                tabIndex={-1}
                aria-label={`${label}, ${place.year}: ${show(value)} ${unit}`}
                cx={x(place.year)}
                cy={y(value)}
                r={4.5}
                style={{ fill: visible(color) }}
                data-dimmed={focus !== null && focus !== key}
                onPointerMove={(e) => onTip(e, tipOf(place.year))}
                onPointerLeave={() => onTip(null)}
                onClick={() => onYear?.(place)}
                onKeyDown={(e: KeyboardEvent) => e.key === "Enter" && onYear?.(place)}
              />
            ),
        ),
      )}
      {named.map((year) => (
        <text key={year} x={x(year)} y={height - 8} textAnchor="middle">
          {year}
        </text>
      ))}
    </svg>
  );
}

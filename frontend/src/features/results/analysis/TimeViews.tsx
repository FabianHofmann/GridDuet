import { useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import type { AnalysisChoices, AnalysisOverTime, GetAnalysisOverTimeArgs, ShownCases } from "../../../core/generated";
import { isAmong, useMarks } from "../../../core/marks";
import { showMoment } from "../../../core/moment";
import { useShortTime } from "../../../ui/useShortTime";
import { useStore } from "../../../core/store";
import { meanOf } from "../../../ui/scale";
import { rangeOf, TimeChart } from "../../../ui/TimeChart";
import { useSource } from "../source";
import { spans } from "../spans";
import { useResult } from "../useResult";
import type { ChartFilter } from "./AnalysisPanel";
import { byCase } from "./compared";
import { Heatmap } from "./Heatmap";
import { LinesChart } from "./LinesChart";
import { number, scaleOf, show } from "./numbers";
import { AddedUp, Key, NOTHING, Notes, OtherUnits, RelativeTo, useEmpty, type OnPick, type OnTip } from "./parts";
import { entriesOf, idOf, nameOf as partName } from "./sides";
import { partOf, useChange, useSetup, type Resolved } from "./state";

/** More points than this cannot be seen, so the server averages them. */
const POINTS = 600;
const MOST_DAYS = 366;

interface Props {
  setup: Resolved;
  filter: ChartFilter;
  cases: ShownCases;
  snapshots: AnalysisChoices["snapshots"];
  onTip: OnTip;
  onEmpty: (isEmpty: boolean) => void;
}

interface Picking {
  onPick: OnPick;
  /** What a click on a time does. Nothing without it. */
  hint: string | null;
  /** After that time is shown. */
  onMoment?: () => void;
}

/** The height that is left for a chart. */
function Fill({ children }: { children: (height: number) => ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(300);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setHeight(entry!.contentRect.height));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);
  return (
    <div className="fill" ref={box}>
      <div>{children(Math.max(120, height))}</div>
    </div>
  );
}

/** The panel offers these views only for metrics that have values over time. */
type MetricOverTime = GetAnalysisOverTimeArgs["metric"];

/** Values over time, or each part from its highest to its lowest value. */
export function TimeView(props: Props & Picking & { isSorted: boolean }) {
  const { setup, filter, cases, snapshots, isSorted, hint, onMoment, onPick, onTip, onEmpty } = props;
  const { span, at } = useSetup();
  const isInput = useSource() === "inputs";
  const index = useStore((s) => (isInput ? Math.min(at, snapshots.count - 1) : (s.moment?.index ?? 0)));
  const length = spans(snapshots).find(([name]) => name === span)?.[1];
  const { data, isCurrent } = useResult("get_analysis_over_time", {
    metric: setup.metric.key as MetricOverTime,
    split_by: setup.groupBy,
    // In whole steps, so that playing does not load a new window each time.
    start: length ? Math.floor(index / length) * length : 0,
    count: length,
    points: POINTS,
    sort: isSorted,
    ...filter,
    cases,
  });
  const isEmpty = data?.parts.length === 0;
  useEmpty(isEmpty && isCurrent, onEmpty);
  if (!data) return null;
  // The line above says why there is nothing in a selection.
  if (isEmpty)
    return filter.components ? null : <p className="muted">{data.relative_to !== null ? "No difference." : NOTHING}</p>;
  return <Chart data={data} splitBy={setup.groupBy} note={setup.metric.note} isSorted={data.shares.length > 0} hint={hint} onMoment={onMoment} onPick={onPick} onTip={onTip} />;
}

function Chart(props: Picking & {
  data: AnalysisOverTime;
  splitBy: string;
  note: string;
  isSorted: boolean;
  onTip: OnTip;
}) {
  const { data, splitBy, note, isSorted, hint, onMoment, onPick, onTip } = props;
  const isInput = useSource() === "inputs";
  const moment = useStore((s) => (isInput || hint === null ? null : s.moment));
  const [hover, setHover] = useState<number | null>(null);
  const marks = useMarks();
  /** The case under the pointer. The numbers beside the chart are of this one. */
  const [pane, setPane] = useState(0);
  const [focus, setFocus] = useState<string | null>(null);
  const shortTime = useShortTime(data.snapshots);
  const isStacked = data.is_sum && !isSorted;
  const { panes, unit, range } = useMemo(() => {
    const raw = data.parts.map((part) => part.values.map(number));
    const { factor, unit } = scaleOf(raw.flat(), data.unit);
    const parts = data.parts.map((part, i) => ({
      ...part,
      id: idOf(part),
      values: raw[i]!.map((value) => (value === null ? null : value / factor)),
      mean: number(part.mean) === null ? null : number(part.mean)! / factor,
    }));
    const count = data.parts[0]?.values.length ?? 0;
    const panes = byCase(parts).map(([name, parts]) => ({
      name,
      parts,
      areas: parts.map(({ id, key, color, values }) => ({ id, key, color, values: values.map((v) => v ?? 0) })),
    }));
    // All cases have the same axis, or they could not be compared.
    const ends = panes.flatMap(({ areas }) => (isStacked ? rangeOf(areas, count) : areas.flatMap(({ values }) => values)));
    const range: [number, number] = [
      ends.reduce((a, b) => Math.min(a, b), 0),
      ends.reduce((a, b) => Math.max(a, b), 0),
    ];
    return { panes, unit, range };
  }, [data, isStacked]);
  const active = panes[pane] ?? panes[0]!;

  const last = data.positions.length - 1;
  const step = last > 0 ? data.positions[1]! - data.positions[0]! : 1;
  const start = data.positions[0] ?? 0;
  const isShown =
    !isSorted && moment && moment.index >= start && moment.index < data.positions[last]! + step;
  const cursor = isShown ? Math.floor((moment.index - start) / step) : null;
  const at = hover ?? cursor;
  const each = meanOf(data);
  const nameOf = (index: number) =>
    isSorted
      ? `${Math.round(data.shares[index]! * 100)} % of the time`
      : [shortTime(data.snapshots[index] ?? ""), each].filter(Boolean).join(", ");
  const columns = panes.length > 3 ? 2 : 1;
  const rows = Math.ceil(panes.length / columns);
  const point = (at: number, index: number | null, event: PointerEvent | null) => {
    setHover(index);
    setPane(at);
    const { name, parts } = panes[at]!;
    if (index === null || !event) return onTip(null);
    onTip(event, {
      title: [name, nameOf(index)].filter(Boolean).join(", "),
      rows: parts.map((part) => ({
        color: part.color,
        label: partName(part),
        value: `${show(part.values[index] ?? null)} ${unit}`,
      })),
    });
  };
  const goTo = (index: number) => {
    if (isInput || hint === null || (last === 0 && start === 0)) return;
    void showMoment(data.positions[index]!);
    onMoment?.();
  };
  const title = `${data.label}${isSorted ? ", sorted" : " over time"}`;

  return (
    <div className="analysis-chart">
      <header>
        <h2>{data.label}</h2>
        <RelativeTo name={data.relative_to} />
        <span className="muted">
          {isSorted
            ? `${unit}, reached or exceeded in this share of the time`
            : isInput
              ? unit
              : <>{unit}{hint && <span data-screen>. {hint}</span>}</>}
        </span>
        {note && <span className="muted">({note})</span>}
        {each && <span className="muted">Each point is the {each}, so peaks can be higher<span data-screen>. Show a shorter time to see them</span></span>}
        {data.left_out > 0 && (
          <span className="muted">
            {data.is_sum
              ? `“Other” sums up the ${data.left_out} smallest groups`
              : `Shows ${active.parts.length} of ${active.parts.length + data.left_out}, those with the ${data.metric === "price" ? "most energy" : "highest values"}`}
          </span>
        )}
        <Notes notes={data.notes} />
        <OtherUnits units={data.other_units} />
        <AddedUp data={data} by={[splitBy]} />
      </header>
      <div className="analysis-body">
        <Fill>
          {(all) => {
            const isSingle = panes.length === 1;
            const height = isSingle ? all : Math.max(110, Math.floor(all / rows) - 26);
            return (
              <div className="panes" style={{ "--columns": columns } as CSSProperties}>
                {panes.map(({ name, parts, areas }, i) => (
                  <section key={name} aria-label={name || undefined}>
                    {!isSingle && <h3>{name}</h3>}
                    {isStacked ? (
                      <TimeChart
                        title={name ? `${title}, ${name}` : title}
                        height={height}
                        labels={data.snapshots}
                        areas={areas}
                        range={range}
                        focus={focus}
                        hover={hover}
                        onHover={(index) => {
                          setHover(index);
                          setPane(i);
                        }}
                        cursor={cursor}
                        onPick={goTo}
                      />
                    ) : (
                      <LinesChart
                        title={name ? `${title}, ${name}` : title}
                        height={height}
                        lines={parts}
                        range={range}
                        ends={
                          isSorted ? ["0 %", "100 %"] : [shortTime(data.snapshots[0] ?? ""), shortTime(data.snapshots.at(-1) ?? "")]
                        }
                        focus={focus}
                        hover={hover}
                        onHover={(index, event) => point(i, index, event)}
                        cursor={cursor}
                        onPick={isSorted || isInput || hint === null ? undefined : goTo}
                      />
                    )}
                  </section>
                ))}
              </div>
            );
          }}
        </Fill>
        <Key
          title={[active.name, at === null ? "Mean" : nameOf(at)].filter(Boolean).join(", ")}
          unit={unit}
          hint="Select its components"
          entries={entriesOf(active.parts, ({ mean, values }) => show(at === null ? mean : (values[at] ?? null)))}
          marked={active.parts.map(({ key }) => key).filter((key) => isAmong(marks, [[splitBy, key]]))}
          onFocus={setFocus}
          onPick={(key, add) => onPick(key, null, add)}
        />
      </div>
    </div>
  );
}

/** One part by day and time of day, to see patterns of the day and the year at once. */
export function DayPatternView({ snapshots, ...props }: Props) {
  const wanted = partOf(useSetup(), props.filter.components);
  const { first, last } = snapshots;
  const hasDays = /^\d{4}-\d\d-\d\d/.test(first) && first.slice(0, 10) !== last.slice(0, 10);
  if (!hasDays)
    return (
      <p className="muted">
        A day pattern needs snapshots of at least two days. “Over time” shows a single day.
      </p>
    );
  return <DayPatternChart wanted={wanted} {...props} />;
}

function DayPatternChart(props: Omit<Props, "snapshots"> & { wanted: string | null }) {
  const { setup, filter, cases, onTip, onEmpty, wanted } = props;
  const splitBy = setup.groupBy;
  const change = useChange();
  const { data, failed, isCurrent } = useResult("get_day_pattern", {
    metric: setup.metric.key as MetricOverTime,
    split_by: setup.groupBy,
    part: wanted,
    columns: MOST_DAYS,
    ...filter,
    cases,
  });
  // The part may be gone after a new run.
  useEffect(() => {
    if (failed && wanted !== null) change({ part: null });
  }, [failed]);
  const isEmpty = data?.parts.length === 0;
  useEmpty(isEmpty && isCurrent, onEmpty);
  if (!data) return null;
  if (isEmpty) return filter.components ? null : <p className="muted">{NOTHING}</p>;
  const label = data.parts.find(({ key }) => key === data.part)?.label ?? "";
  return (
    <div className="analysis-chart">
      <header>
        <h2>
          {data.label}: {label}
        </h2>
        <span className="muted">Days from left to right, times of the day from top to bottom</span>
        <OtherUnits units={data.other_units} />
        <AddedUp data={data} by={[splitBy]} />
      </header>
      <div className="analysis-body">
        <Heatmap data={data} label={label} onTip={onTip} />
        <Key
          title="Show"
          unit=""
          hint="Show its pattern"
          chosen={data.part}
          entries={data.parts.map((part) => ({ ...part, value: "" }))}
          onFocus={() => undefined}
          onPick={(key) => change({ part: { key, of: filter.components } })}
        />
      </div>
    </div>
  );
}

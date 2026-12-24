import { useEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { useResultSnapshots } from "../../../core/parts";
import type { AnalysisOverTime } from "../../../core/generated";
import { showMoment } from "../../../core/moment";
import { useStore } from "../../../core/store";
import { shortTime } from "../../../ui/scale";
import { TimeChart } from "../../../ui/TimeChart";
import { spans } from "../DispatchPanel";
import { useResult } from "../useResult";
import type { ChartFilter } from "./AnalysisPanel";
import { Heatmap } from "./Heatmap";
import { LinesChart } from "./LinesChart";
import { number, scaleOf, show } from "./numbers";
import { Key, type OnPick, type OnTip } from "./parts";
import { change, useSetup, type Resolved } from "./state";

/** More points than this cannot be seen, so the server averages them. */
const POINTS = 600;
const MOST_DAYS = 366;

interface Props {
  setup: Resolved;
  filter: ChartFilter;
  onTip: OnTip;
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

/** Values over time, or each part from its highest to its lowest value. */
export function TimeView(props: Props & { isSorted: boolean; onPick: OnPick }) {
  const { setup, filter, isSorted, onPick, onTip } = props;
  const span = useSetup((s) => s.span);
  const snapshots = useResultSnapshots();
  const index = useStore((s) => s.moment?.index ?? 0);
  const length = spans(snapshots).find(([name]) => name === span)?.[1];
  const { data } = useResult("get_analysis_over_time", {
    metric: setup.metric.key,
    split_by: setup.groupBy,
    // In whole steps, so that playing does not load a new window each time.
    start: length ? Math.floor(index / length) * length : 0,
    count: length,
    points: POINTS,
    sort: isSorted,
    ...filter,
  });
  if (!data) return null;
  return <Chart data={data} isSorted={data.shares.length > 0} onPick={onPick} onTip={onTip} />;
}

function Chart(props: {
  data: AnalysisOverTime;
  isSorted: boolean;
  onPick: OnPick;
  onTip: OnTip;
}) {
  const { data, isSorted, onPick, onTip } = props;
  const moment = useStore((s) => s.moment);
  const [hover, setHover] = useState<number | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const { parts, unit } = useMemo(() => {
    const raw = data.parts.map((part) => part.values.map(number));
    const { factor, unit } = scaleOf(raw.flat(), data.unit);
    const parts = data.parts.map((part, i) => ({
      ...part,
      values: raw[i]!.map((value) => (value === null ? null : value / factor)),
      mean: number(part.mean) === null ? null : number(part.mean)! / factor,
    }));
    return { parts, unit };
  }, [data]);
  const areas = useMemo(
    () => parts.map(({ key, color, values }) => ({ key, color, values: values.map((v) => v ?? 0) })),
    [parts],
  );
  if (parts.length === 0) return <p className="muted">Nothing to show with these filters.</p>;

  const last = data.positions.length - 1;
  const step = last > 0 ? data.positions[1]! - data.positions[0]! : 1;
  const start = data.positions[0] ?? 0;
  const isShown =
    !isSorted && moment && moment.index >= start && moment.index < data.positions[last]! + step;
  const cursor = isShown ? Math.floor((moment.index - start) / step) : null;
  const at = hover ?? cursor;
  const nameOf = (index: number) =>
    isSorted
      ? `${Math.round(data.shares[index]! * 100)} % of the time`
      : shortTime(data.snapshots[index] ?? "");
  const point = (index: number | null, event: PointerEvent | null) => {
    setHover(index);
    if (index === null || !event) return onTip(null);
    onTip(event, {
      title: nameOf(index),
      rows: parts.map(({ color, label, values }) => ({
        color,
        label,
        value: `${show(values[index] ?? null)} ${unit}`,
      })),
    });
  };
  const goTo = (index: number) => {
    if (last > 0 || start > 0) void showMoment(data.positions[index]!);
  };
  const title = `${data.label}${isSorted ? ", sorted" : " over time"}`;

  return (
    <div className="analysis-chart">
      <header>
        <h2>{data.label}</h2>
        <span className="muted">
          {isSorted
            ? `${unit}, reached or exceeded in this share of the time`
            : `${unit}. Click a time to see it in Dispatch, too`}
        </span>
      </header>
      <div className="analysis-body">
        <Fill>
          {(height) =>
            data.is_sum && !isSorted ? (
              <TimeChart
                title={title}
                height={height}
                labels={data.snapshots}
                areas={areas}
                focus={focus}
                hover={hover}
                onHover={setHover}
                cursor={cursor}
                onPick={goTo}
              />
            ) : (
              <LinesChart
                title={title}
                height={height}
                lines={parts}
                ends={
                  isSorted ? ["0 %", "100 %"] : [nameOf(0), nameOf(data.snapshots.length - 1)]
                }
                focus={focus}
                hover={hover}
                onHover={point}
                cursor={cursor}
                onPick={isSorted ? undefined : goTo}
              />
            )
          }
        </Fill>
        <Key
          title={at === null ? "Mean" : nameOf(at)}
          unit={unit}
          hint="Select its components"
          entries={parts.map((part) => ({
            ...part,
            value: show(at === null ? part.mean : (part.values[at] ?? null)),
          }))}
          onFocus={setFocus}
          onPick={(key, add) => onPick(key, null, add)}
        />
      </div>
    </div>
  );
}

/** One part by day and time of day, to see patterns of the day and the year at once. */
export function DayPatternView({ setup, filter, onTip }: Props) {
  const wanted = useSetup((s) => s.part);
  const { first, last } = useResultSnapshots();
  const hasDays = /^\d{4}-\d\d-\d\d/.test(first) && first.slice(0, 10) !== last.slice(0, 10);
  if (!hasDays)
    return (
      <p className="muted">
        A day pattern needs snapshots of at least two days. “Over time” shows a single day.
      </p>
    );
  return <DayPatternChart wanted={wanted} setup={setup} filter={filter} onTip={onTip} />;
}

function DayPatternChart({ setup, filter, onTip, wanted }: Props & { wanted: string | null }) {
  const { data, failed } = useResult("get_day_pattern", {
    metric: setup.metric.key,
    split_by: setup.groupBy,
    part: wanted,
    columns: MOST_DAYS,
    ...filter,
  });
  // The part may be gone after a new run.
  useEffect(() => {
    if (failed && wanted !== null) change({ part: null });
  }, [failed]);
  if (!data) return null;
  const label = data.parts.find(({ key }) => key === data.part)?.label ?? "";
  return (
    <div className="analysis-chart">
      <header>
        <h2>
          {data.label}: {label}
        </h2>
        <span className="muted">Days from left to right, times of the day from top to bottom</span>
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
          onPick={(key) => change({ part: key })}
        />
      </div>
    </div>
  );
}

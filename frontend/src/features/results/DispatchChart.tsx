import { useEffect, useMemo, useRef, useState } from "react";
import type { Dispatch } from "../../core/generated";
import { showMoment } from "../../core/moment";
import { useResultSnapshots } from "../../core/parts";
import { useStore } from "../../core/store";
import { formatShort, readable, shortTime } from "../../ui/scale";
import { TimeChart } from "../../ui/TimeChart";
import type { Chosen } from "./chosen";
import { spans, type Span } from "./spans";
import { useResult } from "./useResult";
import "./results.css";

/** More points than this cannot be seen, so the server averages them. */
const POINTS = 400;

const number = (value: Dispatch["mean_demand"]) => (typeof value === "number" ? value : 0);
const numbers = (values: Dispatch["demand"]) => values.map(number);

interface Props {
  chosen: Chosen;
  span: Span;
  onSpan: (span: Span) => void;
  busCarrier: string | undefined;
  onBusCarrier: (busCarrier: string | undefined) => void;
  /** Hears which energy carrier the chart really has. */
  onShown: (busCarrier: string | null) => void;
}

/** Supply, demand and price over time, of the selection or the whole network. */
export function DispatchChart(props: Props) {
  const { chosen, span, onSpan, busCarrier, onBusCarrier, onShown } = props;
  const snapshots = useResultSnapshots();
  const moment = useStore((s) => s.moment);
  const choices = useMemo(() => spans(snapshots), [snapshots.count, snapshots.first, snapshots.last]);
  const length = choices.find(([name]) => name === span)?.[1];
  // The window moves in whole steps, so that playing does not reload it each time.
  const start = length ? Math.floor((moment?.index ?? 0) / length) * length : 0;
  const { data, failed } = useResult("get_dispatch", {
    components: chosen.refs,
    bus_carrier: busCarrier,
    start,
    count: length,
    points: POINTS,
  });
  // The chosen energy carrier may be gone after a new run.
  useEffect(() => {
    if (failed) onBusCarrier(undefined);
  }, [failed]);
  const shown = data?.bus_carriers.length ? data.bus_carrier : null;
  useEffect(() => onShown(shown), [shown]);
  if (!data) return null;
  if (data.bus_carriers.length === 0)
    return data.missing.length === chosen.refs?.length ? null : (
      <p className="muted">
        Nothing here has a supply or demand of its own. Lines and transformers only pass energy on.
        Properties shows the flow of a single one.
      </p>
    );

  return (
    <div className="dispatch">
      <div className="choices">
        {data.bus_carriers.length > 1 && (
          <select
            data-agent="show_overview.bus_carrier"
            aria-label="Energy carrier"
            value={data.bus_carrier}
            onChange={(e) => onBusCarrier(e.target.value)}
          >
            {data.bus_carriers.map((carrier) => (
              <option key={carrier} value={carrier}>
                {carrier || "No carrier"}
              </option>
            ))}
          </select>
        )}
        {choices.length > 0 && (
          <span className="segments" role="group" aria-label="Time span">
            {(["All", ...choices.map(([name]) => name)] as Span[]).map((name) => (
              <button data-agent="show_overview.span" key={name} aria-pressed={name === span} onClick={() => onSpan(name)}>
                {name}
              </button>
            ))}
          </span>
        )}
      </div>
      <Charts data={data} />
    </div>
  );
}

function Charts({ data }: { data: Dispatch }) {
  const moment = useStore((s) => s.moment);
  const [hover, setHover] = useState<number | null>(null);
  const [focus, setFocus] = useState<string | null>(null);

  /** Without a load there is no demand to compare with. */
  const hasDemand = data.demand.some((value) => value !== 0);
  const { areas, demand, meanDemand, unit } = useMemo(() => {
    const raw = data.supply.map((area) => numbers(area.values));
    const { factor, unit } = readable([...raw.flat(), ...numbers(data.demand)], data.unit);
    const scale = (values: number[]) => values.map((value) => value / factor);
    return {
      areas: data.supply.map((area, i) => ({
        key: `${area.type}/${area.carrier}/${area.label}`,
        label: area.label,
        color: area.color,
        values: scale(raw[i]!),
        mean: number(area.mean) / factor,
      })),
      demand: scale(numbers(data.demand)),
      meanDemand: number(data.mean_demand) / factor,
      unit,
    };
  }, [data]);
  const price = useMemo(
    () => (data.mean_price === null ? null : numbers(data.price)),
    [data],
  );

  // Use the height of the panel, which the user can enlarge.
  const box = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(200);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setHeight(entry!.contentRect.height));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const last = data.positions.length - 1;
  const step = last > 0 ? data.positions[1]! - data.positions[0]! : 1;
  const isShown =
    moment && moment.index >= data.start && moment.index < data.positions[last]! + step;
  const cursor = isShown ? Math.floor((moment.index - data.start) / step) : null;
  const at = hover ?? cursor;
  const read = (values: number[], mean: number) =>
    formatShort(at === null ? mean : (values[at] ?? 0));
  const shared = {
    labels: data.snapshots,
    hover,
    onHover: setHover,
    cursor,
    onPick: (index: number) => {
      // One snapshot is the whole period, so there is nothing to choose.
      if (last > 0 || data.start > 0) void showMoment(data.positions[index]!);
    },
  };

  return (
    <div className="charts" ref={box}>
      <div>
        <h3>
          Supply and demand, {unit}
          {data.other_units.length > 0 && <small> without what is counted in {data.other_units.join(" or ")}</small>}
        </h3>
        <TimeChart
          title={`Supply and demand, ${unit}`}
          height={Math.max(100, (height - 48) * 0.68)}
          areas={areas}
          line={hasDemand ? demand : undefined}
          focus={focus}
          {...shared}
        />
        <h3>Price, {data.price_unit}</h3>
        {price ? (
          <TimeChart
            title={`Price, ${data.price_unit}`}
            height={Math.max(52, (height - 48) * 0.32)}
            line={price}
            {...shared}
          />
        ) : (
          <p className="muted">
            Unknown. A run finds no prices if units are on or off, or built as a whole.
          </p>
        )}
      </div>
      <table className="key">
        <thead>
          <tr>
            <th>{at === null ? "Mean" : shortTime(data.snapshots[at] ?? "")}</th>
            <th className="number">{unit}</th>
          </tr>
        </thead>
        <tbody onPointerLeave={() => setFocus(null)}>
          {areas.map(({ key, label, color, values, mean }) => (
            <tr key={key} onPointerEnter={() => setFocus(key)}>
              <td>
                <i className="dot" style={{ background: color }} /> {label}
              </td>
              <td className="number">{read(values, mean)}</td>
            </tr>
          ))}
          {hasDemand && (
            <tr>
              <td>
                <i className="stroke" /> Demand
              </td>
              <td className="number">{read(demand, meanDemand)}</td>
            </tr>
          )}
          {price && (
            <tr>
              <td>Price, {data.price_unit}</td>
              <td className="number">{read(price, number(data.mean_price))}</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

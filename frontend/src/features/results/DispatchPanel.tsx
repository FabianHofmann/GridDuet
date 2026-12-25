import { useEffect, useMemo, useRef, useState } from "react";
import { useResultSnapshots } from "../../core/parts";
import type { Dispatch, ShowDispatchArgs } from "../../core/generated";
import { useKept } from "../../core/kept";
import { setPlaying, showMoment, useFlows } from "../../core/moment";
import { useRequest } from "../../core/opened";
import { useResultsReady, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { formatShort, readable, shortTime } from "../../ui/scale";
import { TimeChart } from "../../ui/TimeChart";
import { TimeBar } from "./TimeBar";
import { useResult } from "./useResult";
import "./results.css";

/** More points than this cannot be seen, so the server averages them. */
const POINTS = 400;
const HOURS = { Year: 8760, Month: 730, Week: 168, Day: 24 };
export type Span = keyof typeof HOURS | "All";

const number = (value: Dispatch["mean_demand"]) => (typeof value === "number" ? value : 0);
const numbers = (values: Dispatch["demand"]) => values.map(number);

const ISO_DATE = /^\d{4}-\d\d-\d\d/;

/** How many snapshots each span has, for the spans that are shorter than the whole. */
export function spans({ count, first, last }: { count: number; first: string; last: string }) {
  if (!ISO_DATE.test(first) || !ISO_DATE.test(last)) return [];
  const hours = (Date.parse(last) - Date.parse(first)) / 3_600_000 / (count - 1);
  if (!(hours > 0)) return [];
  return Object.entries(HOURS)
    .map(([name, length]) => [name as Span, Math.round(length / hours)] as const)
    .filter(([, length]) => length >= 2 && length < count);
}

export default function DispatchPanel() {
  const network = useStore((s) => s.session?.network.id);
  return (
    <>
      <TimeBar />
      <DispatchView key={network} />
    </>
  );
}

function DispatchView() {
  const selection = useStore((s) => s.session!.selection);
  const snapshots = useResultSnapshots();
  const moment = useStore((s) => s.moment);
  const [span, setSpan] = useKept<Span>("dispatch span", "All");
  const [busCarrier, setBusCarrier] = useKept<string | undefined>("dispatch kind of bus", undefined);
  const [onlyBus, setOnlyBus] = useKept("dispatch at one bus", false);
  const { prices } = useFlows();
  const selected = selection.length === 1 ? selection[0]! : null;
  // A bus that is newer than the results has none.
  const only = selected?.type === "Bus" && prices.has(selected.name) ? selected.name : null;
  const bus = onlyBus ? only : null;

  const take = (request: ShowDispatchArgs) => {
    // For one bus, which is selected already, or for the whole network.
    setOnlyBus(Boolean(request.bus));
    setBusCarrier(request.bus_carrier ?? undefined);
    setSpan(request.span ?? "All");
    setPlaying(false);
    void showMoment(request.snapshot ?? null);
  };
  useRequest("show_dispatch", take, { ready: useResultsReady() });
  useTold("dispatch", { bus, bus_carrier: busCarrier ?? null, span });

  const choices = useMemo(() => spans(snapshots), [snapshots.count, snapshots.first, snapshots.last]);
  const length = choices.find(([name]) => name === span)?.[1];
  // The window moves in whole steps, so that playing does not reload it each time.
  const start = length ? Math.floor((moment?.index ?? 0) / length) * length : 0;
  const { data, failed } = useResult("get_dispatch", {
    bus,
    bus_carrier: bus ? null : busCarrier,
    start,
    count: length,
    points: POINTS,
  });
  // The chosen kind of bus may be gone after a new run.
  useEffect(() => {
    if (failed) setBusCarrier(undefined);
  }, [failed]);
  if (!data) return null;

  return (
    <div className="panel dispatch">
      <div className="choices">
        {data.bus_carriers.length > 1 && !bus && (
          <select
            data-agent="show_dispatch.bus_carrier"
            aria-label="Kind of bus"
            value={data.bus_carrier}
            onChange={(e) => setBusCarrier(e.target.value)}
          >
            {data.bus_carriers.map((carrier) => (
              <option key={carrier} value={carrier}>
                {carrier || "No carrier"}
              </option>
            ))}
          </select>
        )}
        {only && (
          <label>
            <input
              data-agent="show_dispatch.bus"
              type="checkbox"
              checked={onlyBus}
              onChange={(e) => setOnlyBus(e.target.checked)}
            />{" "}
            Only {only}
          </label>
        )}
        {choices.length > 0 && (
          <span className="segments" role="group" aria-label="Time span">
            {(["All", ...choices.map(([name]) => name)] as Span[]).map((name) => (
              <button data-agent="show_dispatch.span" key={name} aria-pressed={name === span} onClick={() => setSpan(name)}>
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

  const { areas, demand, meanDemand, unit } = useMemo(() => {
    const raw = data.supply.map((area) => numbers(area.values));
    const { factor, unit } = readable([...raw.flat(), ...numbers(data.demand)], "MW");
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
          Supply and demand{data.bus ? ` at ${data.bus}` : ""}, {unit}
        </h3>
        <TimeChart
          title={`Supply and demand, ${unit}`}
          height={Math.max(100, (height - 48) * 0.68)}
          areas={areas}
          line={demand}
          focus={focus}
          {...shared}
        />
        <h3>Price, per MWh</h3>
        {price ? (
          <TimeChart
            title="Price, per MWh"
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
          <tr>
            <td>
              <i className="stroke" /> Demand
            </td>
            <td className="number">{read(demand, meanDemand)}</td>
          </tr>
          {price && (
            <tr>
              <td>Price, per MWh</td>
              <td className="number">{read(price, number(data.mean_price))}</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

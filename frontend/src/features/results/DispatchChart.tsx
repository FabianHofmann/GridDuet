import { useEffect, useMemo, useRef, useState } from "react";
import { visible } from "../../core/colors";
import type { Dispatch } from "../../core/generated";
import { showMoment } from "../../core/moment";
import { useResultSnapshots } from "../../core/parts";
import { useShortTime } from "../../ui/useShortTime";
import { useStore } from "../../core/store";
import { formatShort, meanOf, readable } from "../../ui/scale";
import { rangeOf, TimeChart } from "../../ui/TimeChart";
import type { Chosen } from "../../core/chosen";
import { spans, type Span } from "./spans";
import { useCurrency } from "./Currency";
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
}

/** Supply, demand and price over time, of the selection or the whole network. */
export function DispatchChart({ chosen, span, onSpan }: Props) {
  const snapshots = useResultSnapshots();
  const moment = useStore((s) => s.moment);
  const choices = useMemo(() => spans(snapshots), [snapshots.count, snapshots.first, snapshots.last]);
  const length = choices.find(([name]) => name === span)?.[1];
  // The window moves in whole steps, so that playing does not reload it each time.
  const start = length ? Math.floor((moment?.index ?? 0) / length) * length : 0;
  const { data } = useResult("get_dispatch", {
    components: chosen.refs,
    start,
    count: length,
    points: POINTS,
  });
  if (!data) return null;
  if (data.bus_carriers.length === 0)
    return data.missing.length === chosen.refs?.length ? null : (
      <p className="muted">
        Nothing here has a supply or demand of its own. Lines and transformers only pass energy on.
        Explain shows the flow of a single one.
      </p>
    );

  return (
    <div className="dispatch">
      <div className="choices">
        {choices.length > 0 && (
          <span className="segments" role="group" aria-label="Time span">
            {(["All", ...choices.map(([name]) => name)] as Span[]).map((name) => (
              <button data-agent="show_overview.span" key={name} aria-pressed={name === span} onClick={() => onSpan(name)}>
                {name}
              </button>
            ))}
          </span>
        )}
        <OnlyOne data={data} isWhole={chosen.refs === null} />
      </div>
      <Charts data={data} view={JSON.stringify([chosen.refs, start, length, data.bus_carrier])} />
    </div>
  );
}

/** Says that other energies are left out, because one chart has one balance and one price. */
function OnlyOne({ data, isWhole }: { data: Dispatch; isWhole: boolean }) {
  const others = data.bus_carriers.filter((carrier) => carrier !== data.bus_carrier);
  if (others.length === 0) return null;
  // The panel on the left has no buses without an energy carrier.
  const named = others.filter((carrier) => carrier !== "");
  const [first] = named;
  return (
    <span className="muted">
      Shows only {data.bus_carrier || "buses without an energy carrier"}.{" "}
      {isWhole && first
        ? `To see ${named.length === 1 ? first : "another energy carrier"}, select it on the left`
        : // A click on the left would replace the selection.
          `Statistics has ${others.length === 1 && first ? first : "the others"}, too`}
    </span>
  );
}

/** The lowest and highest value of each network in the same view, so that a switch between them keeps the scale. */
const ranges = new Map<string, Map<number, [number, number]>>();

/** The scale that all open networks share, as far as someone has looked at them, and with which others. */
function useSharedRange(data: Dispatch, view: string) {
  const network = useStore((s) => s.session!.network.id);
  const networks = useStore((s) => s.session!.networks);
  return useMemo(() => {
    const [low, high] = rangeOf(
      data.supply.map(({ label, color, values }) => ({ key: label, color, values: numbers(values) })),
      data.positions.length,
    );
    const known = ranges.get(view) ?? new Map<number, [number, number]>();
    ranges.set(view, known.set(network, [low, Math.max(high, ...numbers(data.demand))]));
    const open = networks.filter(({ id }) => known.has(id));
    const range = open.reduce<[number, number]>(
      ([a, b], { id }) => [Math.min(a, known.get(id)![0]), Math.max(b, known.get(id)![1])],
      [0, 0],
    );
    return { range, others: open.filter(({ id }) => id !== network).map(({ name }) => name) };
  }, [data, view, network, networks]);
}

function Charts({ data, view }: { data: Dispatch; view: string }) {
  const currency = useCurrency();
  const priceUnit = `${currency ? `${currency} ` : ""}${data.price_unit}`;
  const { range, others } = useSharedRange(data, view);
  const moment = useStore((s) => s.moment);
  const [hover, setHover] = useState<number | null>(null);
  const [focus, setFocus] = useState<string | null>(null);

  /** Without a load there is no demand to compare with. */
  const hasDemand = data.demand.some((value) => value !== 0);
  const { areas, demand, meanDemand, unit, shown } = useMemo(() => {
    const raw = data.supply.map((area) => numbers(area.values));
    const { factor, unit } = readable([...raw.flat(), ...numbers(data.demand), ...range], data.unit);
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
      shown: range.map((value) => value / factor) as [number, number],
    };
  }, [data, range]);
  const shortTime = useShortTime(data.snapshots);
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
  const each = meanOf(data);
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
          {each && <small> each point is the {each}</small>}
          {others.length > 0 && <small> same scale as {others.join(", ")}</small>}
        </h3>
        <TimeChart
          title={`Supply and demand, ${unit}`}
          height={Math.max(100, (height - 48) * 0.68)}
          areas={areas}
          line={hasDemand ? demand : undefined}
          range={shown}
          focus={focus}
          {...shared}
        />
        <h3>Price, {priceUnit}</h3>
        {price ? (
          <TimeChart
            title={`Price, ${priceUnit}`}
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
            <th>{at === null ? "Mean" : [shortTime(data.snapshots[at] ?? ""), each].filter(Boolean).join(", ")}</th>
            <th className="number">{unit}</th>
          </tr>
        </thead>
        <tbody onPointerLeave={() => setFocus(null)}>
          {areas.map(({ key, label, color, values, mean }) => (
            <tr key={key} onPointerEnter={() => setFocus(key)}>
              <td>
                <i className="dot" style={{ background: visible(color) }} /> {label}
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
              <td>Price, {priceUnit}</td>
              <td className="number">{read(price, number(data.mean_price))}</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

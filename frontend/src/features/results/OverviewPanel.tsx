import { useMemo, useState } from "react";
import type { ComponentType, Ref, ShowOverviewArgs, Statistics } from "../../core/generated";
import { useKept } from "../../core/kept";
import { refKey } from "../../core/preview";
import { useRequest } from "../../core/opened";
import { setPlaying, showMoment } from "../../core/moment";
import { select, useResultsReady, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { format, formatShort, readable } from "../../ui/scale";
import { nameOf, type Chosen } from "./chosen";
import { ComponentTables } from "./ComponentTables";
import { DispatchChart } from "./DispatchChart";
import type { Span } from "./spans";
import { TimeBar } from "./TimeBar";
import { useChosen } from "./useChosen";
import { useResult } from "./useResult";
import "./results.css";

type Row = Statistics["carriers"][number];
type NumberKey = {
  [K in keyof Row]: Row[K] extends Row["supplied"] ? K : never;
}[keyof Row];

const number = (value: unknown) => (typeof value === "number" ? value : null);
/** What the part below the network shows. */
const VIEWS = { time: "Over time", technologies: "By technology", components: "By component" } as const;
type View = keyof typeof VIEWS;

export default function OverviewPanel() {
  const network = useStore((s) => s.session?.network.id);
  return (
    <>
      <TimeBar />
      <Overview key={network} />
    </>
  );
}

/** The results of what is selected, or of the whole network. */
function Overview() {
  const chosen = useChosen();
  const [view, setView] = useKept<View>("overview view", "time");
  const [span, setSpan] = useKept<Span>("overview span", "All");
  const [busCarrier, setBusCarrier] = useKept<string | undefined>("overview energy carrier", undefined);
  /** The type of component that the agent talks about. */
  const [wanted, setWanted] = useState<{ type: ComponentType } | null>(null);
  const { data } = useResult("get_statistics", { components: chosen.refs });
  // From the results, because what is at a bus may have changed since.
  const { data: behind } = useResult("find_result_components", { components: chosen.refs ?? [] });
  const isChosen = useMemo(() => {
    if (!chosen.refs) return () => true;
    const keys = new Set([...chosen.refs, ...(behind ?? [])].map(refKey));
    return (ref: Ref) => keys.has(refKey(ref));
  }, [chosen.refs, behind]);
  /** The energy carrier in the chart. The selection may have nothing at the wanted one. */
  const [shownKind, setShownKind] = useState<string | null>(null);

  const take = (request: ShowOverviewArgs) => {
    setView(request.view ?? "time");
    setWanted(request.type ? { type: request.type } : null);
    setBusCarrier(request.bus_carrier ?? undefined);
    setSpan(request.span ?? "All");
    setPlaying(false);
    void showMoment(request.snapshot ?? null);
  };
  useRequest("show_overview", take, { ready: useResultsReady() });
  useTold("overview", {
    view,
    bus_carrier: view === "time" ? shownKind : null,
    span: view === "time" ? span : "All",
  });

  if (!data) return null;
  return (
    <div className="panel overview">
      <Totals data={data} chosen={chosen} />
      {data.missing.length > 0 && (
        <p className="warning" role="note">
          {nameOf(data.missing)} {data.missing.length === 1 ? "is" : "are"} not part of these results.
        </p>
      )}
      <span className="segments" role="group" aria-label="Show results">
        {(Object.keys(VIEWS) as View[]).map((key) => (
          <button
            data-agent="show_overview.view"
            key={key}
            aria-pressed={key === view}
            onClick={() => {
              setView(key);
              setWanted(null);
            }}
          >
            {VIEWS[key]}
          </button>
        ))}
      </span>
      {view === "time" ? (
        <DispatchChart
          chosen={chosen}
          span={span}
          onSpan={setSpan}
          busCarrier={busCarrier}
          onBusCarrier={setBusCarrier}
          onShown={setShownKind}
        />
      ) : view === "technologies" ? (
        <CarrierTable rows={data.carriers} isChosen={isChosen} />
      ) : (
        <ComponentTables wanted={wanted} isChosen={isChosen} />
      )}
    </div>
  );
}

function Totals({ data, chosen }: { data: Statistics; chosen: Chosen }) {
  const { carriers, prices, objective, total_cost } = data;
  const loads = carriers.filter((row) => row.type === "Load");
  /** One sum for each unit. Loads that only give, such as emissions, are no demand. */
  const demands = [...Map.groupBy(loads, ({ unit }) => unit)]
    .map(([unit, rows]) => ({
      unit,
      used: rows.reduce((sum, row) => sum + (number(row.withdrawn) ?? 0), 0),
    }))
    .filter(({ used }, _, all) => used !== 0 || all.length === 1);
  const cost = number(total_cost) ?? 0;
  // The objective leaves out the capital cost of capacity that exists already.
  const isMore =
    !chosen.refs && Math.abs(cost - (number(objective) ?? 0)) > 1e-3 * Math.abs(cost);
  return (
    <div className="totals">
      <div className="scope">
        <strong title={chosen.name}>{chosen.name}</strong>
        {chosen.refs ? (
          <button
            data-agent="select show_overview.components"
            className="link"
            onClick={() => select([])}
          >
            Show the whole network
          </button>
        ) : (
          <small>Select something to see only that</small>
        )}
      </div>
      <dl>
        <Fact label={`Total cost${isMore ? ", with existing capacity" : ""}`} value={formatShort(cost)} />
        {prices.map(({ bus_carrier, unit, price }) => (
          <Fact
            key={bus_carrier}
            label={`Mean price${prices.length > 1 ? `, ${bus_carrier}` : ""}`}
            value={price === null ? "unknown" : format(number(price) ?? 0, 2)}
            unit={price === null ? "with whole units" : `per ${unit}`}
          />
        ))}
        {isMore && <Fact label="Objective" value={formatShort(number(objective) ?? 0)} />}
        {demands.map(({ unit, used }) => {
          const { factor, unit: name } = readable([used], unit);
          return <Fact key={unit} label="Demand" value={formatShort(used / factor)} unit={name} />;
        })}
      </dl>
    </div>
  );
}

/** MWh if a row counts it, and else what most rows count. Tonnes cannot be added to MWh. */
function mainUnit(rows: Row[]) {
  const counts = Map.groupBy(rows, ({ unit }) => unit);
  if (counts.has("MWh") || counts.size === 0) return "MWh";
  return [...counts].reduce((most, next) => (next[1].length > most[1].length ? next : most))[0];
}

const Fact = (props: { label: string; value: string; unit?: string }) => (
  <div>
    <dt>{props.label}</dt>
    <dd>
      {props.value} {props.unit && <small>{props.unit}</small>}
    </dd>
  </div>
);

function CarrierTable({ rows, isChosen }: { rows: Row[]; isChosen: (ref: Ref) => boolean }) {
  /** The components behind a row, which has only what is chosen. */
  const members = ({ type, carrier }: Row) =>
    useStore
      .getState()
      .items.filter(
        (item) => item.type === type && (item.values.carrier ?? "") === carrier && isChosen(item),
      );
  const values = (key: NumberKey) => rows.map((row) => number(row[key]));
  const isUsed = (key: NumberKey) => values(key).some((value) => value);
  const counts = mainUnit(rows);
  const scaleOf = (unit: string) => {
    const same = rows.filter((row) => row.unit === unit);
    return readable(
      same.flatMap((row) => [number(row.supplied), number(row.withdrawn), number(row.curtailed)]),
      unit,
    );
  };
  const energy = scaleOf(counts);
  /** What counts something else than the others says so in its own cell. */
  const amount = (value: number, { unit }: Row) => {
    const own = unit === counts ? energy : scaleOf(unit);
    return `${formatShort(value / own.factor)}${unit === counts ? "" : ` ${own.unit}`}`;
  };

  const columns: { key: NumberKey; title: string; bar?: boolean; text: (v: number, row: Row) => string }[] =
    [
      { key: "supplied", title: `Supplied, ${energy.unit}`, bar: true, text: amount },
      { key: "withdrawn", title: `Withdrawn, ${energy.unit}`, bar: true, text: amount },
      { key: "curtailed", title: `Curtailed, ${energy.unit}`, text: amount },
      { key: "capacity", title: "Capacity", text: (v, row) => `${formatShort(v)} ${row.capacity_unit}` },
      { key: "capacity_added", title: "Added", text: (v, row) => `${formatShort(v)} ${row.capacity_unit}` },
      { key: "capacity_factor", title: "In use", text: (v) => `${format(v * 100)} %` },
      { key: "capital_cost", title: "Capital cost", bar: true, text: formatShort },
      { key: "operating_cost", title: "Operating cost", bar: true, text: formatShort },
      { key: "market_value", title: `Earned per ${counts}`, text: (v, row) => `${format(v, 2)}${row.unit === counts ? "" : ` per ${row.unit}`}` },
    ];
  const shown = columns.filter(({ key }) => isUsed(key));
  const isAmount = (key: NumberKey) => key === "supplied" || key === "withdrawn";
  /** A bar compares with others, which takes the same unit. */
  const hasBar = (row: Row, key: NumberKey) =>
    !isGrid(row) && (!isAmount(key) || row.unit === counts);
  // Lines pass on the energy of others, so they would dwarf all other bars.
  const isGrid = (row: Row) => row.type === "Line" || row.type === "Transformer";
  const largest = new Map(
    shown.map(({ key }) => [
      key,
      rows.reduce((most, row) => (hasBar(row, key) ? Math.max(most, number(row[key]) ?? 0) : most), 0),
    ]),
  );

  return (
    <table className="carriers">
      <thead>
        <tr>
          <th>Technology</th>
          {shown.map(({ key, title }) => (
            <th key={key} className="number">
              {title}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={`${row.type}/${row.carrier}`}>
            <td>
              <button
                data-agent="select"
                className="link"
                title={`Select these components of the type ${row.type}`}
                onClick={() => select(members(row))}
              >
                <i className="dot" style={{ background: row.color }} /> {row.label}{" "}
                <small>
                  {row.type}
                  {row.other_units.length > 0 && `, without ${row.other_units.join(" or ")}`}
                </small>
              </button>
            </td>
            {shown.map(({ key, bar, text }) => {
              const value = number(row[key]);
              const share = bar && value && hasBar(row, key) ? value / (largest.get(key) || 1) : 0;
              return (
                <td key={key} className="number">
                  {value === null ? "" : value === 0 ? <span className="muted">0</span> : text(value, row)}
                  {share > 0 && (
                    <i className="bar" style={{ width: `${share * 100}%`, background: row.color }} />
                  )}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

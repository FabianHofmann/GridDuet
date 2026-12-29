import { useMemo, useState } from "react";
import { ChevronDown, Lightbulb } from "lucide-react";
import { setExplained, useExplained } from "../../core/explained";
import type { ComponentType, Ref, ShowOverviewArgs, Statistics } from "../../core/generated";
import { useKept } from "../../core/kept";
import { refKey } from "../../core/preview";
import { useRequest } from "../../core/opened";
import { setPlaying, showMoment } from "../../core/moment";
import { moveFlows, useMotion } from "../../core/motion";
import { select, useResultsReady, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { format, formatShort, readable } from "../../ui/scale";
import { nameOf } from "../../core/chosen";
import { ComponentTables } from "./ComponentTables";
import { DispatchChart } from "./DispatchChart";
import { Explain } from "./explain/Explain";
import { Figures } from "./Figures";
import { PreviousRun } from "./PreviousRun";
import { Scope } from "./Scope";
import type { Span } from "./spans";
import { TimeBar } from "./TimeBar";
import { useChosen } from "../../core/useChosen";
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
  const [hasAllPrices, setAllPrices] = useKept("overview prices", false);
  /** The type of component that the agent talks about. */
  const [wanted, setWanted] = useState<{ type: ComponentType } | null>(null);
  const data = useResult("get_statistics", { components: chosen.refs }).data as Statistics | null;
  // From the results, because what is at a bus may have changed since.
  const { data: behind } = useResult("find_result_components", { components: chosen.refs ?? [] });
  const isChosen = useMemo(() => {
    if (!chosen.refs) return () => true;
    const keys = new Set([...chosen.refs, ...(behind ?? [])].map(refKey));
    return (ref: Ref) => keys.has(refKey(ref));
  }, [chosen.refs, behind]);

  const { isMoving } = useMotion();
  const isExplained = useExplained((s) => s.isOpen);
  const take = (request: ShowOverviewArgs) => {
    setView(request.view ?? "time");
    setWanted(request.type ? { type: request.type } : null);
    setSpan(request.span ?? "All");
    if (request.explained != null) setExplained(request.explained);
    if (request.all_prices != null) setAllPrices(request.all_prices);
    if (request.moving_arrows != null) moveFlows(request.moving_arrows);
    setPlaying(false);
    void showMoment(request.snapshot ?? null);
  };
  useRequest("show_overview", take, { ready: useResultsReady() });
  useTold("overview", {
    view,
    span: view === "time" ? span : "All",
    explained: isExplained,
    all_prices: hasAllPrices,
    moving_arrows: isMoving,
  });

  if (!data) return null;
  return (
    <div className="panel overview">
      <div className="totals">
        <Scope chosen={chosen} />
        <Figures data={data} isWhole={!chosen.refs} folding={{ isOpen: hasAllPrices, onOpen: setAllPrices }} />
      </div>
      {data.previous && <PreviousRun data={data} previous={data.previous} />}
      {data.missing.length > 0 && (
        <p className="warning" role="note">
          {nameOf(data.missing)} {data.missing.length === 1 ? "is" : "are"} not part of these results.
        </p>
      )}
      <div className="overview-tools">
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
      <button
        data-agent="show_overview.explained explain_result"
        className="explain-button"
        aria-expanded={isExplained}
        title="What drives these results"
        onClick={() => setExplained(!isExplained)}
      >
        <Lightbulb /> Explain <ChevronDown className="chevron" />
      </button>
      </div>
      {isExplained && <Explain />}
      {view === "time" ? (
        <DispatchChart
          chosen={chosen}
          span={span}
          onSpan={setSpan}
        />
      ) : view === "technologies" ? (
        <CarrierTable rows={data.carriers} isChosen={isChosen} />
      ) : (
        <ComponentTables wanted={wanted} isChosen={isChosen} />
      )}
    </div>
  );
}

/** MWh if a row counts it, and else what most rows count. Tonnes cannot be added to MWh. */
function mainUnit(rows: Row[]) {
  const counts = Map.groupBy(rows, ({ unit }) => unit);
  if (counts.has("MWh") || counts.size === 0) return "MWh";
  return [...counts].reduce((most, next) => (next[1].length > most[1].length ? next : most))[0];
}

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

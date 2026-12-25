import { useState } from "react";
import type { ComponentType, Statistics } from "../../core/generated";
import { useKept } from "../../core/kept";
import { useRequest } from "../../core/opened";
import { select, useStore } from "../../core/store";
import { format, formatShort, readable } from "../../ui/scale";
import { ComponentTables } from "./ComponentTables";
import { useResult } from "./useResult";
import "./results.css";

type Row = Statistics["carriers"][number];
type NumberKey = {
  [K in keyof Row]: Row[K] extends Row["supplied"] ? K : never;
}[keyof Row];

const number = (value: unknown) => (typeof value === "number" ? value : null);
const members = ({ type, carrier }: Row) =>
  useStore
    .getState()
    .items.filter((item) => item.type === type && (item.values.carrier ?? "") === carrier);

export default function OverviewPanel() {
  const network = useStore((s) => s.session?.network.id);
  return <Overview key={network} />;
}

function Overview() {
  const { data } = useResult("get_statistics");
  const [by, setBy] = useKept<"carrier" | "component">("overview by", "carrier");
  /** The type of component that the agent talks about. */
  const [wanted, setWanted] = useState<{ type: ComponentType } | null>(null);
  useRequest("open_panel", ({ type }) => {
    setBy(type ? "component" : "carrier");
    setWanted(type ? { type } : null);
  });
  if (!data) return null;
  const { carriers, prices, objective, total_cost } = data;
  const demand = carriers.filter((row) => row.type === "Load");
  const used = demand.reduce((sum, row) => sum + (number(row.withdrawn) ?? 0), 0);
  const energy = readable([used], "MWh");
  const cost = number(total_cost) ?? 0;
  // The objective leaves out the capital cost of capacity that exists already.
  const isMore = Math.abs(cost - (number(objective) ?? 0)) > 1e-3 * Math.abs(cost);
  return (
    <div className="panel overview">
      <dl>
        <Fact label={`Total cost${isMore ? ", with existing capacity" : ""}`} value={formatShort(cost)} />
        {prices.map(({ bus_carrier, price }) => (
          <Fact
            key={bus_carrier}
            label={`Mean price${prices.length > 1 ? `, ${bus_carrier}` : ""}`}
            value={price === null ? "unknown" : format(number(price) ?? 0, 2)}
            unit={price === null ? "with whole units" : "per MWh"}
          />
        ))}
        {isMore && <Fact label="Objective" value={formatShort(number(objective) ?? 0)} />}
        <Fact label="Demand" value={formatShort(used / energy.factor)} unit={energy.unit} />
      </dl>
      <span className="segments" role="group" aria-label="Rows">
        {(["carrier", "component"] as const).map((key) => (
          <button data-agent="open_panel.type" key={key} aria-pressed={key === by} onClick={() => {
              setBy(key);
              setWanted(null);
            }}>
            By {key}
          </button>
        ))}
      </span>
      {by === "carrier" ? <CarrierTable rows={carriers} /> : <ComponentTables wanted={wanted} />}
    </div>
  );
}

const Fact = (props: { label: string; value: string; unit?: string }) => (
  <div>
    <dt>{props.label}</dt>
    <dd>
      {props.value} {props.unit && <small>{props.unit}</small>}
    </dd>
  </div>
);

function CarrierTable({ rows }: { rows: Row[] }) {
  const values = (key: NumberKey) => rows.map((row) => number(row[key]));
  const isUsed = (key: NumberKey) => values(key).some((value) => value);
  const energy = readable(
    [...values("supplied"), ...values("withdrawn"), ...values("curtailed")],
    "MWh",
  );
  const amount = (value: number) => formatShort(value / energy.factor);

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
      { key: "market_value", title: "Earned per MWh", text: (v) => format(v, 2) },
    ];
  const shown = columns.filter(({ key }) => isUsed(key));
  // Lines pass on the energy of others, so they would dwarf all other bars.
  const isGrid = (row: Row) => row.type === "Line" || row.type === "Transformer";
  const largest = new Map(
    shown.map(({ key }) => [
      key,
      rows.reduce((most, row) => (isGrid(row) ? most : Math.max(most, number(row[key]) ?? 0)), 0),
    ]),
  );

  return (
    <table className="carriers">
      <thead>
        <tr>
          <th>Carrier</th>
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
                title={`Select every ${row.type} of this carrier`}
                onClick={() => select(members(row))}
              >
                <i className="dot" style={{ background: row.color }} /> {row.label}{" "}
                <small>{row.type}</small>
              </button>
            </td>
            {shown.map(({ key, bar, text }) => {
              const value = number(row[key]);
              const share = bar && value && !isGrid(row) ? value / (largest.get(key) || 1) : 0;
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

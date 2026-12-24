import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import { LineChart } from "../../ui/LineChart";
import { select, showError, useStore } from "../../core/store";
import type { ComponentType, ResultSeries, ResultTables } from "../../core/generated";
import "./results.css";

const TITLES: Record<string, string> = {
  p: "Power",
  p0: "Flow from bus0 to bus1",
  e: "Stored energy",
  marginal_price: "Marginal price",
};
/** Infinite values come as the text "inf". */
const format = (value: number | "inf" | "-inf" | null, digits = 0) =>
  value === null ? "–" : typeof value === "string" ? value : value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });

type Column<T> = [string, (row: T) => string];

function Table<T extends { name: string }>(props: {
  type: ComponentType;
  rows: T[];
  columns: Column<T>[];
}) {
  if (props.rows.length === 0) return null;
  return (
    <table>
      <thead>
        <tr>
          <th>{props.type}</th>
          {props.columns.map(([title]) => (
            <th key={title} className="number">
              {title}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {props.rows.slice(0, 200).map((row) => (
          <tr key={row.name}>
            <td>
              <button className="link" onClick={() => select({ type: props.type, name: row.name })}>
                {row.name}
              </button>
            </td>
            {props.columns.map(([title, read]) => (
              <td key={title} className="number">
                {read(row)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function SelectedSeries({ results }: { results: ResultTables }) {
  const selection = useStore((s) => s.session!.selection);
  const [data, setData] = useState<ResultSeries | null>(null);
  const [missing, setMissing] = useState(false);
  const ref = selection.length === 1 ? selection[0] : undefined;

  useEffect(() => {
    setData(null);
    setMissing(false);
    if (!ref) return;
    let current = true;
    callAction("get_results", { type: ref.type, name: ref.name })
      .then((next) => current && "series" in next && setData(next))
      .catch((error) => {
        if (!current) return;
        if (results.outdated) setMissing(true);
        else showError(error);
      });
    return () => {
      current = false;
    };
  }, [ref?.type, ref?.name, results]);

  if (!ref) return <p className="muted">Select one component to see its time series.</p>;
  if (missing) return <p className="muted">{ref.name} is not part of these results.</p>;
  if (!data) return null;
  return Object.entries(data.series).map(([key, { unit, values }]) => (
    <LineChart
      key={key}
      title={`${ref.name}: ${TITLES[key] ?? key}`}
      unit={unit ?? ""}
      labels={data.snapshots}
      values={values.map((value) => value ?? 0)}
    />
  ));
}

export default function ResultsPanel() {
  const results = useStore((s) => s.results);
  if (!results)
    return <p className="panel muted">No results yet. Press “Optimize” or ask the agent.</p>;
  return (
    <div className="panel results">
      <div>
        <p>
          <span className="muted">Objective</span>
          <br />
          <span className="objective">{format(results.objective)}</span>
          {results.outdated && (
            <span className="warning"> ⚠ Outdated: the network changed since.</span>
          )}
        </p>
        <SelectedSeries results={results} />
      </div>
      <Table
        type="Generator"
        rows={results.generators}
        columns={[
          ["Energy, MWh", (g) => format(g.energy_mwh)],
          ["Capacity, MW", (g) => format(g.capacity_mw)],
        ]}
      />
      <Table
        type="Line"
        rows={results.lines}
        columns={[
          ["Highest loading", (l) => (l.max_loading === null ? "–" : `${format(l.max_loading * 100)} %`)],
          ["Capacity, MVA", (l) => format(l.capacity_mva)],
        ]}
      />
      <Table
        type="Bus"
        rows={results.buses}
        columns={[["Mean price, per MWh", (b) => format(b.mean_price, 2)]]}
      />
      <Table
        type="Store"
        rows={results.stores}
        columns={[
          ["Highest energy, MWh", (s) => format(s.max_energy_mwh)],
          ["Capacity, MWh", (s) => format(s.capacity_mwh)],
        ]}
      />
    </div>
  );
}

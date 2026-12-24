import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import { LineChart } from "../../ui/LineChart";
import { select, showError, useStore } from "../../core/store";
import type { ComponentType, ResultSeries, ResultTables } from "../../core/generated";
import "./results.css";

const TITLES: Record<string, string> = {
  p: "Power",
  e: "Stored energy",
  state_of_charge: "Stored energy",
  marginal_price: "Marginal price",
};
const MOST_ROWS = 200;

type Table = ResultTables["tables"][number];
type Column = Table["columns"][number];

/** Infinite values come as the text "inf". */
const format = (value: string | number | null | undefined, digits = 0) =>
  value == null
    ? "–"
    : typeof value === "string"
      ? value
      : value.toLocaleString(undefined, {
          minimumFractionDigits: digits,
          maximumFractionDigits: digits,
        });

function title(type: ComponentType, output: string) {
  const port = /^p(\d+)$/.exec(output)?.[1];
  if (!port) return TITLES[output] ?? output;
  // Lines and transformers lose nothing in the optimization, so one flow says it all.
  if (type === "Line" || type === "Transformer") return "Flow from bus0 to bus1";
  return `Power taken from bus${port}`;
}

/** Small amounts need decimals, but all rows of a column should have the same. */
function formatter({ key, kind }: Column, rows: Table["rows"]) {
  if (kind === "price") return (row: Table["rows"][number]) => format(row[key], 2);
  if (kind === "share")
    return ({ [key]: value }: Table["rows"][number]) =>
      typeof value === "number" ? `${format(value * 100)} %` : format(value);
  const largest = rows.reduce((most, row) => {
    const value = row[key];
    return typeof value === "number" ? Math.max(most, Math.abs(value)) : most;
  }, 0);
  const digits = largest === 0 || largest >= 100 ? 0 : largest >= 10 ? 1 : 2;
  return (row: Table["rows"][number]) => format(row[key], digits);
}

function ResultTable({ table: { type, columns, rows } }: { table: Table }) {
  const cells = columns.map((column) => ({ ...column, text: formatter(column, rows) }));
  const align = (column: Column) => (column.kind === "text" ? undefined : "number");
  return (
    <table>
      <thead>
        <tr>
          <th>{type}</th>
          {cells.map((column) => (
            <th key={column.key} className={align(column)}>
              {column.label}
              {column.unit && `, ${column.unit}`}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.slice(0, MOST_ROWS).map((row) => (
          <tr key={row.name}>
            <td>
              <button className="link" onClick={() => select([{ type, name: String(row.name) }])}>
                {row.name}
              </button>
            </td>
            {cells.map((column) => (
              <td key={column.key} className={align(column)}>
                {column.text(row)}
              </td>
            ))}
          </tr>
        ))}
        {rows.length > MOST_ROWS && (
          <tr>
            <td className="muted" colSpan={columns.length + 1}>
              The first {MOST_ROWS} of {rows.length.toLocaleString()}
            </td>
          </tr>
        )}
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
  if (Object.keys(data.series).length === 0)
    return <p className="muted">{ref.name} has no results over time.</p>;
  return Object.entries(data.series).map(([key, { unit, values }]) => (
    <LineChart
      key={key}
      title={`${ref.name}: ${title(ref.type, key)}`}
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
      {results.tables.map((table) => (
        <ResultTable key={table.type} table={table} />
      ))}
    </div>
  );
}

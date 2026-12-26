import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import type { ComponentType, Ref, ResultSeries, ResultTables } from "../../core/generated";
import { useStore } from "../../core/store";
import { LineChart } from "../../ui/LineChart";
import { ExplainButton } from "./explain/ExplainButton";
import { formatter, type Table } from "./numbers";
import "./results.css";

const TITLES: Record<string, string> = {
  p: "Power",
  e: "Stored energy",
  state_of_charge: "Stored energy",
  marginal_price: "Marginal price",
};

function title(type: ComponentType, output: string) {
  const port = /^p(\d+)$/.exec(output)?.[1];
  if (!port) return TITLES[output] ?? output;
  // Lines and transformers lose nothing in the optimization, so one flow says it all.
  if (type === "Line" || type === "Transformer") return "Flow from bus0 to bus1";
  return `Power taken from bus${port}`;
}

/** Below the properties of a component: what the optimization found for it. */
export function SelectedResults() {
  const results = useStore((s) => s.results);
  const period = useStore((s) => s.session!.results?.period ?? null);
  const selection = useStore((s) => s.session!.selection);
  const isDrafting = useStore((s) => s.draft !== null);
  const only = selection.length === 1 ? selection[0]! : null;
  if (!results || !only || isDrafting) return null;
  const table = results.tables.find(({ type }) => type === only.type);
  const row = table?.rows.find(({ name }) => name === only.name);
  return (
    <details className="selected-results" open>
      <summary>
        Results{period !== null && ` of ${period}`}
        {results.outdated && <span className="warning"> outdated</span>}
      </summary>
      <ExplainButton text="What drives this?" />
      {table && row && <Numbers table={table} row={row} />}
      <Series item={only} results={results} hasNumbers={row !== undefined} />
    </details>
  );
}

const Numbers = ({ table, row }: { table: Table; row: Table["rows"][number] }) => (
  <dl>
    {table.columns
      .filter(({ kind }) => kind !== "text")
      .map((column) => (
        <div key={column.key}>
          <dt>
            {column.label}
            {column.unit && `, ${column.unit}`}
          </dt>
          <dd>{formatter(column, table.rows)(row)}</dd>
        </div>
      ))}
  </dl>
);

function Series(props: { item: Ref; results: ResultTables; hasNumbers: boolean }) {
  const { item, results, hasNumbers } = props;
  const [data, setData] = useState<ResultSeries | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    setData(null);
    setMissing(false);
    let current = true;
    callAction("get_results", { type: item.type, name: item.name })
      .then((next) => current && "series" in next && setData(next))
      // It is newer than the results. They may not say yet that they are outdated.
      .catch(() => current && setMissing(true));
    return () => {
      current = false;
    };
  }, [item.type, item.name, results]);

  if (missing) return <p className="muted">{item.name} is not part of these results.</p>;
  if (!data) return null;
  if (Object.keys(data.series).length === 0)
    return hasNumbers ? null : <p className="muted">{item.name} has no results.</p>;
  return Object.entries(data.series).map(([key, { unit, values }]) => (
    <LineChart
      key={key}
      title={title(item.type, key)}
      unit={unit ?? ""}
      labels={data.snapshots}
      values={values.map((value) => value ?? 0)}
    />
  ));
}

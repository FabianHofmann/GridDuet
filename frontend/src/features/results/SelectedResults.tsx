import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import type { ComponentType, Ref, ResultSeries, ResultTables } from "../../core/generated";
import { useStore } from "../../core/store";
import { LineChart } from "../../ui/LineChart";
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

/** The only selected component, which has results of its own. */
export function useOnly(): Ref | null {
  const selection = useStore((s) => s.session!.selection);
  return selection.length === 1 ? selection[0]! : null;
}

/** What a component does over the whole period, in a few numbers. */
export function SelectedNumbers({ item, title }: { item: Ref; title?: string }) {
  const table = useStore((s) => s.results?.tables.find(({ type }) => type === item.type));
  const row = table?.rows.find(({ name }) => name === item.name);
  if (!table || !row) return null;
  return (
    <section className="selected-results">
      {title && <h3>{title}</h3>}
      <Numbers table={table} row={row} />
    </section>
  );
}

/** The same over time. */
export function SelectedSeries({ item }: { item: Ref }) {
  const results = useStore((s) => s.results);
  if (!results) return null;
  return (
    <section className="selected-results">
      <Series item={item} results={results} />
    </section>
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

function Series({ item, results }: { item: Ref; results: ResultTables }) {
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

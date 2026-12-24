import { useEffect, useRef } from "react";
import type { ComponentType } from "../../core/generated";
import { select, useStore } from "../../core/store";
import { formatter, type Column, type Table } from "./numbers";
import "./results.css";

const MOST_ROWS = 200;

/** The numbers of each component, with one table for each type. */
export function ComponentTables({ wanted }: { wanted: ComponentType | null }) {
  const results = useStore((s) => s.results);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (wanted) box.current?.querySelector(`[data-type="${wanted}"]`)?.scrollIntoView();
  }, [wanted]);
  return (
    <div className="components" ref={box}>
      {results?.tables.map((table) => (
        <ResultTable key={table.type} table={table} />
      ))}
    </div>
  );
}

function ResultTable({ table: { type, columns, rows } }: { table: Table }) {
  const cells = columns.map((column) => ({ ...column, text: formatter(column, rows) }));
  const align = (column: Column) => (column.kind === "text" ? undefined : "number");
  return (
    <table data-type={type}>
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

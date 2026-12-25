import { Download } from "lucide-react";
import { useEffect } from "react";
import type { Analysis } from "../../../core/generated";
import { number, scaleOf, show, toCsv } from "./numbers";
import type { OnPick } from "./parts";
import { change, useSetup } from "./state";

interface Props {
  data: Analysis;
  isSplit: boolean;
  /** This is still the answer to the question before. */
  isWaiting: boolean;
  onPick: OnPick;
}

export function AnalysisTable({ data, isSplit, isWaiting, onPick }: Props) {
  const all = data.groups.flatMap(({ total, values }) => [total, ...values].map(number));
  const { factor, unit } = scaleOf(all, data.unit);
  const save = () => {
    const title = [data.label, data.unit].filter(Boolean).join(", ");
    const head = ["Group", ...(isSplit ? data.parts.map(({ label }) => label) : []), title];
    const rows = data.groups.map(({ label, total, values }) => [
      label,
      ...(isSplit ? values.map(number) : []),
      number(total),
    ]);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([toCsv([head, ...rows])], { type: "text/csv" }));
    link.download = `${data.metric}.csv`;
    link.click();
    // The browser reads it after this.
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
  };
  const isWanted = useSetup((s) => s.save);
  useEffect(() => {
    if (!isWanted || isWaiting) return;
    change({ save: false });
    save();
  }, [isWanted, isWaiting]);
  return (
    <div className="analysis-table">
      <button data-agent="show_statistics.save_csv" onClick={save} disabled={isWaiting}>
        <Download /> Save as CSV
      </button>
      <table>
        <thead>
          <tr>
            <th>{unit}</th>
            {isSplit &&
              data.parts.map((part) => (
                <th key={part.key} className="number">
                  <i className="dot" style={{ background: part.color }} /> {part.label}
                </th>
              ))}
            <th className="number">{isSplit ? "Total" : data.label}</th>
          </tr>
        </thead>
        <tbody>
          {data.groups.map((group) => (
            <tr key={group.key}>
              <td>
                <button
                  data-agent="find_result_components select"
                  className="link"
                  title="Select its components"
                  onClick={(e) => onPick(group.key, null, e.ctrlKey || e.metaKey)}
                >
                  {group.label}
                </button>
              </td>
              {isSplit &&
                group.values.map((value, i) => (
                  <td key={data.parts[i]!.key} className="number">
                    {value === 0 ? <span className="muted">0</span> : show(number(value), factor)}
                  </td>
                ))}
              <td className="number">{show(number(group.total), factor)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

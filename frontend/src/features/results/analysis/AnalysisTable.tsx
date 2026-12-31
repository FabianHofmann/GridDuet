import { Download } from "lucide-react";
import { visible } from "../../../core/colors";
import type { Analysis } from "../../../core/generated";
import { byCase } from "./compared";
import { number, scaleOf, show, toCsv, unitOf } from "./numbers";
import type { IsMarked, OnPick } from "./parts";
import { hasSides, idOf, nameOf } from "./sides";

/** Let the browser save the numbers of a table. */
export function saveCsv(data: Analysis, isSplit: boolean) {
  const title = [data.label, data.relative_to && `difference to ${data.relative_to}`, unitOf(data)].filter(Boolean).join(", ");
  const isComparing = data.groups.some((group) => group.case !== "");
  const isSided = hasSides(data.parts);
  const hasParts = isSplit || isSided;
  const names = data.parts.map((part) => (isSplit ? nameOf(part) : part.label));
  const head = ["Group", ...(isComparing ? ["Case"] : []), ...(hasParts ? names : []), isSided ? `Net of ${title}` : title];
  const rows = data.groups.map(({ label, case: name, total, values }) => [
    label,
    ...(isComparing ? [name] : []),
    ...(hasParts ? values.map(number) : []),
    number(total),
  ]);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([toCsv([head, ...rows])], { type: "text/csv" }));
  link.download = `${data.metric}.csv`;
  link.click();
  // The browser reads it after this.
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

interface Props {
  data: Analysis;
  isSplit: boolean;
  /** This is still the answer to the question before. */
  isWaiting: boolean;
  isMarked: IsMarked;
  onPick: OnPick;
}

export function AnalysisTable({ data, isSplit, isWaiting, isMarked, onPick }: Props) {
  const all = data.groups.flatMap(({ total, values }) => [total, ...values].map(number));
  const { factor, unit } = scaleOf(all, data);
  const isComparing = data.groups.some((group) => group.case !== "");
  const isSided = hasSides(data.parts);
  const hasParts = isSplit || isSided;
  // Without other columns, the cases are side by side.
  const cases = isComparing && !hasParts ? byCase(data.groups).map(([name]) => name) : null;
  const rows = [...Map.groupBy(data.groups, ({ key }) => key).values()];
  const name = (group: Analysis["groups"][number]) => (
    <button
      data-agent="find_result_components select"
      className="link"
      title="Select its components"
      aria-pressed={isMarked(group.key, null)}
      onClick={(e) => onPick(group.key, null, e.ctrlKey || e.metaKey)}
    >
      {group.label}
    </button>
  );
  return (
    <div className="analysis-table">
      <button data-agent="show_statistics.save_csv" onClick={() => saveCsv(data, isSplit)} disabled={isWaiting}>
        <Download /> Save as CSV
      </button>
      <table>
        <thead>
          <tr>
            <th>{unit}</th>
            {isComparing && hasParts && <th>Case</th>}
            {cases?.map((name) => (
              <th key={name} className="number">
                {name}
              </th>
            ))}
            {hasParts &&
              data.parts.map((part) => (
                <th key={idOf(part)} className="number">
                  {isSplit && <i className="dot" style={{ background: visible(part.color) }} />} {isSplit ? nameOf(part) : part.label}
                </th>
              ))}
            {!cases && <th className="number">{isSided ? "Net" : isSplit ? "Total" : data.label}</th>}
          </tr>
        </thead>
        <tbody>
          {cases &&
            rows.map((groups) => (
              <tr key={groups[0]!.key}>
                <td>{name(groups[0]!)}</td>
                {groups.map((group) => (
                  <td key={group.case} className="number">
                    {show(number(group.total), factor)}
                  </td>
                ))}
              </tr>
            ))}
          {!cases && data.groups.map((group) => (
            <tr key={`${group.key}/${group.case}`}>
              <td>{name(group)}</td>
              {isComparing && <td>{group.case}</td>}
              {hasParts &&
                group.values.map((value, i) => (
                  <td key={idOf(data.parts[i]!)} className="number">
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

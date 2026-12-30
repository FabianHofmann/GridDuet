import type { CSSProperties } from "react";
import { visible } from "../../../core/colors";
import type { Analysis } from "../../../core/generated";
import { format, ticks } from "../../../ui/scale";
import { extent, number, scaleOf, show } from "./numbers";
import type { IsMarked, OnPick, OnTip } from "./parts";
import { hasSides, idOf, nameOf } from "./sides";

/** So few split bars have room to be thicker, which makes small parts easier to see. */
const FEW = 4;

interface Props {
  data: Analysis;
  isSplit: boolean;
  /** One colour for all bars, if the groups have none of their own. */
  plain: string | null;
  focus: string | null;
  isMarked: IsMarked;
  onPick: OnPick;
  onTip: OnTip;
}

/** A long name of a network is cut off, but not what follows it: the scenario and the period. */
function CaseName({ name }: { name: string }) {
  const [first, ...others] = name.split(", ");
  return (
    <span className="bars-case" title={name}>
      <span>{first}</span>
      {others.length > 0 && <span>, {others.join(", ")}</span>}
    </span>
  );
}

/** A bar for each group, from zero to both sides, stacked by part. */
export function BarChart({ data, isSplit, plain, focus, isMarked, onPick, onTip }: Props) {
  const rows = data.groups.map((group) => {
    let [low, high] = [0, 0];
    const pieces = data.parts.map((part, i) => {
      const value = extent(group.values[i]);
      const from = value < 0 ? (low += value) : (high += value) - value;
      const color = isSplit ? part.color : (plain ?? group.color);
      return { part, value, from, size: Math.abs(value), color };
    });
    return { group, low, high, pieces: pieces.filter(({ size }) => size > 0) };
  });
  const low = rows.reduce((least, row) => Math.min(least, row.low), 0);
  const high = rows.reduce((most, row) => Math.max(most, row.high), 0);
  const { factor, unit } = scaleOf([low, high], data.unit);
  const span = high - low;
  const isComparing = data.groups.some((group) => group.case !== "");
  const longest = Math.max(...data.groups.map((group) => group.case.length), 0);
  const isSided = hasSides(data.parts);
  /** The sum of a group, or what it supplies and what it withdraws. */
  const valueOf = ({ total, values }: Analysis["groups"][number]) => {
    if (!isSided) return show(number(total), factor);
    const sum = (wanted: string) =>
      data.parts.reduce((sum, { side }, i) => sum + (side === wanted ? extent(values[i]) : 0), 0);
    return `${show(sum("supply"), factor)} / ${show(sum("withdrawal"), factor)}`;
  };
  // The names of the cases and the key leave less room for the numbers of the axis.
  const marks = ticks(low / factor, (span > 0 ? high : low + 1) / factor, isComparing && isSplit ? 2 : 5);
  const [first, last] = [marks[0]! * factor, marks.at(-1)! * factor];
  const at = (value: number) => ((value - first) / (last - first)) * 100;

  return (
    <div className="bars" data-comparing={isComparing} data-sided={isSided} data-few={isSplit && rows.length <= FEW} style={{ "--case": `${longest}ch` } as CSSProperties} role="figure" aria-label={`${data.label} by group`}>
      <div className="bars-axis" aria-hidden>
        <span>{unit}</span>
        {isComparing && <span />}
        <div>
          {marks.map((mark) => (
            <span key={mark} style={{ left: `${at(mark * factor)}%` }}>
              {format(mark, Number.isInteger(mark) ? 0 : mark % 0.1 ? 2 : 1)}
            </span>
          ))}
        </div>
      </div>
      {rows.map(({ group, pieces }, row) => {
        const isFirst = rows[row - 1]?.group.key !== group.key;
        const name = [group.label, group.case].filter(Boolean).join(", ");
        return (
        <button
          data-agent="find_result_components select"
          key={`${group.key}/${group.case}`}
          className="bars-row"
          data-first={isFirst}
          aria-pressed={isMarked(group.key, null)}
          aria-label={isComparing ? `${name} ${valueOf(group)}` : undefined}
          title={`Select what is behind ${group.label}`}
          onClick={(e) => onPick(group.key, null, e.ctrlKey || e.metaKey)}
        >
          <span className="bars-name">{isFirst && group.label}</span>
          {isComparing && <CaseName name={group.case} />}
          <span className="bars-track">
            {marks.map((mark) => (
              <i
                key={mark}
                className={mark === 0 ? "zero" : "mark"}
                style={{ left: `${at(mark * factor)}%` }}
              />
            ))}
            {pieces.map(({ part, value, from, size, color }) => (
              <i
                data-agent="find_result_components select"
                key={idOf(part)}
                className="piece"
                data-marked={isSplit && (isMarked(group.key, part.key) || isMarked(null, part.key))}
                data-dimmed={isSplit && focus !== null && focus !== part.key}
                style={{
                  left: `${at(from)}%`,
                  width: `${(size / (last - first)) * 100}%`,
                  background: visible(color),
                }}
                onPointerMove={(e) =>
                  onTip(e, {
                    title: name,
                    rows: [
                      {
                        color,
                        label: isSplit ? nameOf(part) : part.label,
                        value: `${show(value, factor)} ${unit}`,
                      },
                    ],
                  })
                }
                onPointerLeave={() => onTip(null)}
                onClick={(e) => {
                  if (!isSplit) return;
                  e.stopPropagation();
                  onPick(group.key, part.key, e.ctrlKey || e.metaKey);
                }}
              />
            ))}
          </span>
          <span className="bars-value">{valueOf(group)}</span>
        </button>
        );
      })}
    </div>
  );
}

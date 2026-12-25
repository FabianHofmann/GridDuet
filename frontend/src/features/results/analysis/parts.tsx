import type { PointerEvent } from "react";

/** Select the components of a group, and of one part of it. */
export type OnPick = (group: string | null, part: string | null, add: boolean) => void;

export interface Tip {
  title: string;
  rows: { color: string; label: string; value: string }[];
}
export type OnTip = {
  (event: PointerEvent, tip: Tip): void;
  (event: null): void;
};
export interface ShownTip extends Tip {
  x: number;
  y: number;
}

export function Tooltip({ tip }: { tip: ShownTip | null }) {
  if (!tip) return null;
  // On the side of the pointer that has more space.
  const side = tip.x > window.innerWidth / 2 ? { right: window.innerWidth - tip.x + 14 } : { left: tip.x + 14 };
  const end = tip.y > window.innerHeight / 2 ? { bottom: window.innerHeight - tip.y + 10 } : { top: tip.y + 10 };
  return (
    <div className="tip" role="tooltip" style={{ ...side, ...end }}>
      <p>{tip.title}</p>
      {tip.rows.map(({ color, label, value }) => (
        <div key={label}>
          <i style={{ background: color }} />
          <strong>{value}</strong> {label}
        </div>
      ))}
    </div>
  );
}

export interface Entry {
  key: string;
  label: string;
  color: string;
  value: string;
}

/** The parts of a chart with their numbers. */
export function Key(props: {
  title: string;
  unit: string;
  entries: Entry[];
  hint: string;
  chosen?: string | null;
  onFocus: (key: string | null) => void;
  onPick: (key: string, add: boolean) => void;
}) {
  const { title, unit, entries, hint, chosen, onFocus, onPick } = props;
  return (
    <table className="analysis-key">
      <thead>
        <tr>
          <th>{title}</th>
          <th className="number">{unit}</th>
        </tr>
      </thead>
      <tbody onPointerLeave={() => onFocus(null)}>
        {entries.map(({ key, label, color, value }) => (
          <tr key={key} onPointerEnter={() => onFocus(key)}>
            <td>
              <button
                data-agent="find_result_components select show_statistics.part"
                className="link"
                title={hint}
                aria-pressed={chosen === undefined ? undefined : chosen === key}
                onClick={(e) => onPick(key, e.ctrlKey || e.metaKey)}
              >
                <i className="dot" style={{ background: color }} /> {label}
              </button>
            </td>
            <td className="number">{value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

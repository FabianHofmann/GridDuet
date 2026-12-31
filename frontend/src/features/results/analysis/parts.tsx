import { useEffect, type PointerEvent } from "react";
import { visible } from "../../../core/colors";
import { Tip as Frame } from "../../../ui/Tip";

/** Select the components of a group, and of one part of it. */
export type OnPick = (group: string | string[] | null, part: string | null, add: boolean) => void;

/** Whether a group, one part of it or that part in all groups was clicked. */
export type IsMarked = (group: string | null, part: string | null) => boolean;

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

export const NOTHING = "Nothing to show with these filters.";

/** Tells the line above a chart that there is nothing in it, for as long as it is there. */
export function useEmpty(isEmpty: boolean, onEmpty: (isEmpty: boolean) => void) {
  useEffect(() => {
    onEmpty(isEmpty);
    return () => onEmpty(false);
  }, [isEmpty]);
}

export function Tooltip({ tip }: { tip: ShownTip | null }) {
  if (!tip) return null;
  return (
    <Frame x={tip.x} y={tip.y}>
      <p>{tip.title}</p>
      {tip.rows.map(({ color, label, value }, i) => (
        <div key={i}>
          <i style={{ background: visible(color) }} />
          <strong>{value}</strong> {label}
        </div>
      ))}
    </Frame>
  );
}

export interface Entry {
  key: string;
  label: string;
  color: string;
  value: string;
  /** What is withdrawn, if the value is only what is supplied. */
  withdrawn?: string;
}

/** Says that a chart cannot add up everything, such as tonnes and MWh. */
export const OtherUnits = ({ units, areLimits = false }: { units: string[]; areLimits?: boolean }) =>
  units.length > 0 && (
    <span className="muted">Without what is counted in {units.join(" or ")}<span data-screen>. Select {areLimits ? "such a limit" : "its energy carrier"} to see it</span></span>
  );

/** Says that the numbers are differences. */
export const RelativeTo = ({ name }: { name: string | null }) =>
  name !== null && <strong className="relative">Difference to {name}</strong>;

/** What to know about the networks that a chart compares. */
export const Notes = ({ notes }: { notes: string[] }) =>
  notes.map((note) => (
    <span key={note} className="muted" role="note">
      {note}
    </span>
  ));

/** Groups that have a single energy carrier each. */
const APART: (string | null)[] = ["bus_carrier", "bus"];

/** Says that a mark can add up different energies, such as power and heat. */
export function AddedUp({ data, by }: { data: { energy_carriers: string[]; is_sum?: boolean }; by: (string | null)[] }) {
  const { energy_carriers: kinds } = data;
  if (kinds.length < 2 || by.some((key) => APART.includes(key))) return null;
  const names = kinds.length === 2 ? kinds.join(" and ") : `${kinds.length} energy carriers`;
  return <span className="muted">{data.is_sum === false ? "Mixes" : "Adds up"} {names}. Group by energy carrier to tell them apart</span>;
}

/** The parts of a chart with their numbers. */
export function Key(props: {
  title: string;
  unit: string;
  entries: Entry[];
  hint: string;
  chosen?: string | null;
  /** The entries that were clicked. */
  marked?: string[];
  onFocus: (key: string | null) => void;
  onPick: (key: string, add: boolean) => void;
}) {
  const { title, unit, entries, hint, chosen, marked, onFocus, onPick } = props;
  const isSided = entries.some(({ withdrawn }) => withdrawn !== undefined);
  return (
    <table className="analysis-key" data-sided={isSided}>
      <thead>
        <tr>
          <th>{isSided && unit ? `${title}, ${unit}` : title}</th>
          <th className="number">{isSided ? "Supply" : unit}</th>
          {isSided && <th className="number">Withdrawal</th>}
        </tr>
      </thead>
      <tbody onPointerLeave={() => onFocus(null)}>
        {entries.map(({ key, label, color, value, withdrawn }) => (
          <tr key={key} onPointerEnter={() => onFocus(key)}>
            <td>
              <button
                data-agent="find_result_components select show_statistics.part edit_report.change"
                className="link"
                title={hint}
                aria-pressed={marked ? marked.includes(key) : chosen === undefined ? undefined : chosen === key}
                onClick={(e) => onPick(key, e.ctrlKey || e.metaKey)}
              >
                <i className="dot" style={{ background: visible(color) }} /> {label}
              </button>
            </td>
            <td className="number">{value}</td>
            {isSided && <td className="number">{withdrawn}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

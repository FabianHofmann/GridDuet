import { useState } from "react";
import type { OpenNetwork } from "../../../core/generated";
import { act, useStore } from "../../../core/store";
import { haveYears } from "./years";

/** Which year of which pathway each open network stands for. Investment periods are years already. */
export function PathwayTable() {
  const networks = useStore((s) => s.session!.networks);
  const [isOpen, setOpen] = useState(!haveYears(networks));
  if (networks.length < 2) return null;
  return (
    <details data-agent="page" className="pathways" open={isOpen} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Year of each network</summary>
      <table>
        <thead>
          <tr>
            <th>Network</th>
            <th>Year</th>
            <th>Pathway</th>
          </tr>
        </thead>
        <tbody>
          {networks.map((network) => (
            <Row key={network.id} network={network} />
          ))}
        </tbody>
      </table>
    </details>
  );
}

function Row({ network: { id, name, year, pathway, periods } }: { network: OpenNetwork }) {
  const save = (input: HTMLInputElement) => {
    if (!input.reportValidity()) return;
    const text = input.value.trim();
    if (input.name === "pathway") {
      if (text !== pathway) void act("set_pathways", { networks: [{ network: id, pathway: text }] });
      return;
    }
    const next = text ? Number(text) : null;
    if (next !== year) void act("set_pathways", { networks: [{ network: id, year: next }] });
  };
  const common = {
    onBlur: (e: React.FocusEvent<HTMLInputElement>) => save(e.currentTarget),
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (e.key === "Enter") save(e.currentTarget);
    },
  };
  return (
    <tr>
      <td>{name}</td>
      <td>
        {periods.length > 0 ? (
          <span className="muted">{periods.join(", ")}</span>
        ) : (
          // Another value starts the field anew, and leaves the other one alone.
          <input key={year} data-agent="set_pathways.networks" aria-label={`Year of ${name}`} type="number" min={1900} max={2199} step={1} placeholder="None" defaultValue={year ?? ""} {...common} />
        )}
      </td>
      <td>
        <input key={pathway} data-agent="set_pathways.networks" name="pathway" aria-label={`Pathway of ${name}`} maxLength={100} placeholder="Such as early" defaultValue={pathway} {...common} />
      </td>
    </tr>
  );
}

import { ListFilter } from "lucide-react";
import { useRef } from "react";
import { visible } from "../../../core/colors";
import type { AnalysisChoices } from "../../../core/generated";
import { useChange, type Resolved, type Where } from "./state";

/** An energy carrier is a selection on the left, with the same numbers. */
const ELSEWHERE = "bus_carrier";

/** One type of composite is a choice, too, because most components are in none. */
const isChoice = (key: string, count: number) => count > (key === "composite_type" ? 0 : 1);

/** Keep only some groups. Nothing ticked in a column means all of it. */
export function Filter({ choices, setup }: { choices: AnalysisChoices; setup: Resolved }) {
  const change = useChange();
  const menu = useRef<HTMLDivElement>(null);
  const columns = choices.groupings.filter(
    ({ key, values }) => key !== ELSEWHERE && isChoice(key, values.length),
  );
  const { where } = setup;

  const toggle = (key: string, value: string) => {
    const old = where[key] ?? [];
    const values = old.includes(value) ? old.filter((v) => v !== value) : [...old, value];
    const next: Where = { ...where, [key]: values };
    if (values.length === 0) delete next[key];
    change({ where: next, part: null });
  };
  return (
    <>
      <button
        data-agent="step"
        popoverTarget="analysis-filter"
        className={setup.filters > 0 ? "active" : ""}
        onClick={(e) => {
          const { left, bottom } = e.currentTarget.getBoundingClientRect();
          const { style } = menu.current!;
          style.top = `${bottom + 6}px`;
          style.left = `${Math.max(10, Math.min(left, window.innerWidth - 560))}px`;
        }}
      >
        <ListFilter /> Filter{setup.filters > 0 && ` (${setup.filters})`}
      </button>
      <div id="analysis-filter" ref={menu} popover="auto" className="filter" aria-label="Filter">
        <div className="filter-columns">
          {columns.map(({ key, label, values }) => (
            <fieldset key={key}>
              <legend>{label}</legend>
              {values.map((value) => (
                <label key={value.key}>
                  <input
                    data-agent="show_statistics.where"
                    type="checkbox"
                    checked={where[key]?.includes(value.key) ?? false}
                    onChange={() => toggle(key, value.key)}
                  />
                  {(key === "carrier" || key === "type") && (
                    <i className="dot" style={{ background: visible(value.color) }} />
                  )}
                  {value.label} <small>{value.components.toLocaleString()}</small>
                </label>
              ))}
            </fieldset>
          ))}
        </div>
        <button
          data-agent="show_statistics.where"
          disabled={setup.filters === 0}
          onClick={() => change({ where: {}, part: null })}
        >
          Show everything
        </button>
      </div>
    </>
  );
}

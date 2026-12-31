import { ListFilter } from "lucide-react";
import { useRef, useState } from "react";
import { visible } from "../../../core/colors";
import type { AnalysisChoices } from "../../../core/generated";
import { EXCEPT, isApart, useChange, useSetup, type Resolved, type Where } from "./state";

/** One type of composite is a choice, too, because most components are in none. */
const isChoice = (key: string, count: number) => count > (key === "composite_type" ? 0 : 1);

/** Keep only some groups, or leave them out. Nothing ticked in a column means all of it. */
export function Filter({ choices, setup }: { choices: AnalysisChoices; setup: Resolved }) {
  const change = useChange();
  const menu = useRef<HTMLDivElement>(null);
  const columns = choices.groupings.filter(
    // A map of prices has a choice of its own for the energy carrier.
    ({ key, values }) => !(key === "bus_carrier" && isApart(setup)) && isChoice(key, values.length),
  );
  const own = useSetup((chosen) => chosen.where.bus_carrier);
  const { bus_carrier: shown, ...others } = setup.where;
  // Not the one that such a map has chosen by itself.
  const kinds = isApart(setup) ? own : shown;
  const where: Where = kinds ? { ...others, bus_carrier: kinds } : others;
  /** Columns that will leave out what is ticked there. */
  const [excepts, setExcepts] = useState<string[]>([]);
  const nameIn = (key: string) => (`${EXCEPT}${key}` in where || (!(key in where) && excepts.includes(key)) ? `${EXCEPT}${key}` : key);
  const turn = (key: string) => {
    const old = nameIn(key);
    const next = old === key ? `${EXCEPT}${key}` : key;
    setExcepts(next === key ? excepts.filter((one) => one !== key) : [...excepts, key]);
    const { [old]: values, ...others } = where;
    if (values) change({ where: { ...others, [next]: values }, part: null });
  };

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
              <label className="except">
                <input data-agent="show_statistics.where" type="checkbox" role="switch" aria-label={`Leave out ${label}`} checked={nameIn(key) !== key} onChange={() => turn(key)} />
                {nameIn(key) === key ? "Only these" : "All but these"}
              </label>
              {values.map((value) => (
                <label key={value.key}>
                  <input
                    data-agent="show_statistics.where"
                    type="checkbox"
                    checked={where[nameIn(key)]?.includes(value.key) ?? false}
                    onChange={() => toggle(nameIn(key), value.key)}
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
          onClick={() => (setExcepts([]), change({ where: {}, part: null }))}
        >
          Show everything
        </button>
      </div>
    </>
  );
}

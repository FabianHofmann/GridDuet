import { Layers, Plus, X } from "lucide-react";
import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Parts } from "../../core/generated";
import { useCommands } from "../../core/commands";
import { act, useStore } from "../../core/store";
import { discountRate } from "./discount";
import "./parts.css";

/** Divides the network into scenarios and investment periods. */
export function PartsDialog() {
  const parts = useStore((s) => s.session!.parts);
  const dialog = useRef<HTMLDialogElement>(null);
  const [opened, setOpened] = useState(0);
  const open = () => {
    setOpened(opened + 1);
    dialog.current?.showModal();
  };
  // data-agent: set_scenarios set_investment_periods
  useCommands([{ title: "Scenarios and investment periods …", section: "Network", run: open }]);
  return (
    <>
      <button
        data-agent="step"
        className="quiet icon"
        aria-label="Scenarios and periods"
        title="Scenarios and investment periods"
        onClick={open}
      >
        <Layers />
      </button>
      {/* The panel around it can be folded. */}
      {createPortal(
        <dialog ref={dialog} className="parts-dialog" aria-label="Scenarios and periods">
          {/* A new key starts with the current values each time. */}
          <Periods key={`periods ${opened}`} parts={parts} close={() => dialog.current?.close()} />
          <Scenarios key={`scenarios ${opened}`} parts={parts} close={() => dialog.current?.close()} />
          <button data-agent="step" onClick={() => dialog.current?.close()}>Close</button>
        </dialog>,
        document.body,
      )}
    </>
  );
}

interface FormProps {
  parts: Parts;
  close: () => void;
}

function Periods({ parts: { periods }, close }: FormProps) {
  const exist = periods.length > 0;
  const [years, setYears] = useState(periods.map(({ year }) => year).join(", "));
  const [length, setLength] = useState(String(periods.at(-1)?.years ?? 10));
  const known = discountRate(periods);
  const [rate, setRate] = useState(String(known ?? ""));
  const list = years.split(/[\s,;]+/).filter(Boolean).map(Number);
  const isValid =
    list.length > 0 && list.every((y, i) => Number.isInteger(y) && (i === 0 || y > list[i - 1]!));
  return (
    <form
      data-agent="set_investment_periods"
      onSubmit={async (event) => {
        event.preventDefault();
        const done = await act("set_investment_periods", {
          years: list,
          last_period_years: Number(length),
          discount_rate: Number(rate) / 100,
        });
        if (done) close();
      }}
    >
      <h2>Investment periods</h2>
      <p className="muted">
        {exist
          ? "Give components a build_year and a lifetime to say when they exist."
          : "Plan over several years. Each gets the same snapshots and time series first."}
      </p>
      <label>
        First year of each period
        <input
          data-agent="set_investment_periods.years"
          value={years}
          readOnly={exist}
          placeholder="2030, 2040, 2050"
          onChange={(e) => setYears(e.target.value)}
        />
      </label>
      <div className="pair">
        <label>
          Years in the last one
          <input
            data-agent="set_investment_periods.last_period_years"
            type="number"
            min={1}
            required
            value={length}
            onChange={(e) => setLength(e.target.value)}
          />
        </label>
        <label>
          Discount rate, %
          <input
            data-agent="set_investment_periods.discount_rate"
            type="number"
            min={0}
            max={99}
            step="any"
            required
            value={rate}
            onChange={(e) => setRate(e.target.value)}
          />
        </label>
      </div>
      {known === null && (
        <p className="muted">
          The weights of these periods follow no single rate. A change here replaces them.
        </p>
      )}
      <button className={exist ? "" : "primary"} disabled={!isValid}>
        {exist ? "Change length and discount" : "Set periods"}
      </button>
    </form>
  );
}

function Scenarios({ parts: { scenarios }, close }: FormProps) {
  const exist = scenarios.length > 0;
  const [rows, setRows] = useState(
    exist
      ? scenarios.map(({ name, weight }) => ({ name, share: String(+(weight * 100).toFixed(4)) }))
      : [
          { name: "low", share: "50" },
          { name: "high", share: "50" },
        ],
  );
  const total = rows.reduce((sum, { share }) => sum + Number(share), 0);
  const names = rows.map(({ name }) => name.trim());
  const isUnique = names.every(Boolean) && new Set(names).size === names.length;
  const change = (index: number, next: Partial<(typeof rows)[number]>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...next } : row)));
  return (
    <form
      data-agent="set_scenarios"
      onSubmit={async (event) => {
        event.preventDefault();
        const weights = Object.fromEntries(
          rows.map(({ share }, i) => [names[i]!, Number(share) / total]),
        );
        if (await act("set_scenarios", { weights })) close();
      }}
    >
      <h2>Scenarios</h2>
      <p className="muted">
        One investment for several possible futures, such as weather years or prices. The
        optimization weighs them by their probability.
      </p>
      {rows.map((row, index) => (
        <div className="scenario" key={index}>
          <input
            data-agent="set_scenarios.weights"
            aria-label={`Name of scenario ${index + 1}`}
            value={row.name}
            readOnly={exist}
            onChange={(e) => change(index, { name: e.target.value })}
          />
          <input
            data-agent="set_scenarios.weights"
            aria-label={`Probability of scenario ${index + 1}, %`}
            type="number"
            min={0}
            max={100}
            step="any"
            required
            value={row.share}
            onChange={(e) => change(index, { share: e.target.value })}
          />
          <span className="muted">%</span>
          {!exist && (
            <button
              data-agent="set_scenarios.weights"
              type="button"
              className="quiet icon"
              aria-label={`Remove scenario ${index + 1}`}
              disabled={rows.length < 2}
              onClick={() => setRows(rows.filter((_, i) => i !== index))}
            >
              <X />
            </button>
          )}
        </div>
      ))}
      {!exist && (
        <button
          data-agent="set_scenarios.weights"
          type="button"
          className="quiet"
          onClick={() => setRows([...rows, { name: "", share: "0" }])}
        >
          <Plus /> Add a scenario
        </button>
      )}
      {Math.abs(total - 100) > 0.01 && (
        <p className="muted">These add up to {+total.toFixed(2)} %. It must be 100 %.</p>
      )}
      <button
        className={exist ? "" : "primary"}
        disabled={!isUnique || Math.abs(total - 100) > 0.01}
      >
        {exist ? "Change probabilities" : "Set scenarios"}
      </button>
    </form>
  );
}

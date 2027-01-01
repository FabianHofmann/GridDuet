import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Losses, OptimizationSettings, Settings } from "../../core/generated";
import { useStore } from "../../core/store";
import { change, useNetworkSettings } from "./network";
import { choose, DEFAULTS, isChanged, useSolver } from "./settings";

/** The arguments of the optimization, which belong to the network, and the solver. */
export function SettingsPage() {
  const found = useNetworkSettings((s) => s.found);
  if (!found) return null;
  return (
    <div className="settings">
      <NetworkSettings found={found} />
      <SolverSettings solvers={found.solvers} />
    </div>
  );
}

function NetworkSettings({ found }: { found: OptimizationSettings }) {
  const { settings, changed, snapshots, optimized, problem } = found;
  const periods = useStore((s) => s.session!.parts.periods.length);
  const hasProposal = useStore((s) => s.session!.proposal !== null);
  const losses = settings.transmission_losses;
  const hasAdvanced = changed.some((name) => ADVANCED.includes(name));
  const [isOpen, setOpen] = useState(hasAdvanced);
  useEffect(() => {
    if (hasAdvanced) setOpen(true);
  }, [hasAdvanced]);
  const total = snapshots.count * Math.max(1, periods);
  return (
    <section aria-label="What to optimize">
      <h2>
        What to optimize
        {changed.length > 0 && (
          <button
            data-agent="set_optimization_settings.reset"
            className="quiet"
            onClick={() => change({ reset: true })}
          >
            Reset
          </button>
        )}
      </h2>
      <p className="muted">
        The arguments of PyPSA, saved with the network. They count for your runs and for those of
        the agent.{hasProposal && " What the agent proposes to change is in the bar above."}
      </p>
      {problem && (
        <p className="warning" role="alert">
          {problem}
        </p>
      )}
      <Setting label="First snapshot">
        <Time end="first" found={found} />
      </Setting>
      <Setting
        label="Last snapshot"
        hint={
          optimized < total
            ? `Optimizes ${optimized.toLocaleString("en")} of ${total.toLocaleString("en")} snapshots. The results show only these.`
            : `Optimizes all ${total.toLocaleString("en")} snapshots.`
        }
      >
        <Time end="last" found={found} />
      </Setting>
      {periods > 0 && (
        <p className="muted">
          All {periods} investment periods are optimized together, each with these snapshots.
        </p>
      )}
      <GroupedHours found={found} />
      <RollingHorizon found={found} />
      <Setting label="Transmission losses" hint="Of lines and transformers with a resistance.">
        <select
          data-agent="set_optimization_settings.transmission_losses"
          value={losses.mode}
          onChange={(e) =>
            void change({ transmission_losses: { mode: e.target.value as Losses["mode"] } })
          }
        >
          <option value="off">None</option>
          <option value="secants">Secants, to a tolerance</option>
          <option value="tangents">Tangents, a fixed number</option>
        </select>
      </Setting>
      {losses.mode !== "off" && <LossSettings losses={losses} />}
      <Setting
        label="Let units be partly on"
        hint="Faster with unit commitment, and the results have prices."
      >
        <Check name="linearized_unit_commitment" settings={settings} />
      </Setting>
      <details data-agent="page" open={isOpen} onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>More arguments</summary>
        <Setting
          label="Cost of what exists in the objective"
          hint="The capital cost of capacity that is there and can expand."
        >
          <Check name="include_objective_constant" settings={settings} />
        </Setting>
        <Setting label="Big-M" hint="For units that are on or off and can expand.">
          <Amount
            placeholder="Automatic"
            value={settings.committable_big_m === "automatic" ? null : settings.committable_big_m}
            onSave={(value) => change({ committable_big_m: value ?? "automatic" })}
          />
        </Setting>
        <Setting label="Scale of the objective" hint="Only for the solver. Results keep their units.">
          <Amount
            placeholder="1"
            value={settings.objective_scaling}
            onSave={(value) => change({ objective_scaling: value ?? 1 })}
          />
        </Setting>
        <Setting label="Cycle basis" hint="For the flows in a meshed grid.">
          <select
            data-agent="set_optimization_settings.cycle_basis_method"
            value={settings.cycle_basis_method}
            onChange={(e) =>
              void change({
                cycle_basis_method: e.target.value as typeof settings.cycle_basis_method,
              })
            }
          >
            <option value="bfs-refined">Short (bfs-refined)</option>
            <option value="paton">Paton</option>
          </select>
        </Setting>
        <Setting label="Keep all shadow prices" hint="In the network file, to use them in Python.">
          <Check name="assign_all_duals" settings={settings} />
        </Setting>
        <Setting label="Check the inputs first" hint="What it finds is in the log of the solver.">
          <Check name="consistency_check" settings={settings} />
        </Setting>
      </details>
    </section>
  );
}

function GroupedHours({ found }: { found: OptimizationSettings }) {
  const { settings, optimized, solved } = found;
  const { mode } = settings.grouped_hours;
  return (
    <>
      <Setting
        label="Group hours"
        hint={
          mode === "off"
            ? "Fewer snapshots need less memory and time."
            : `Takes ${count(optimized)} snapshots together into ${count(solved)}. The results have one value for each group.`
        }
      >
        <select
          data-agent="set_optimization_settings.grouped_hours"
          value={mode}
          onChange={(e) => void change({ grouped_hours: { mode: e.target.value as typeof mode } })}
        >
          <option value="off">No</option>
          <option value="hours">Blocks of equal length</option>
          <option value="segments">Segments of any length</option>
        </select>
      </Setting>
      {mode !== "off" && (
        <div className="part-of">
          <Setting
            label={mode === "hours" ? "Hours in each block" : "Number of segments"}
            hint={mode === "segments" ? "Short ones where demand and weather change fast." : undefined}
          >
            <Amount
              placeholder=""
              isWhole
              value={settings.grouped_hours[mode] ?? null}
              onSave={(value) => change({ grouped_hours: { mode, [mode]: value } })}
            />
          </Setting>
        </div>
      )}
    </>
  );
}

function RollingHorizon({ found }: { found: OptimizationSettings }) {
  const { horizon = null, overlap = null } = found.settings.rolling_horizon;
  const hint =
    horizon === null
      ? "Optimizes the dispatch in windows, one after the other. Such as 168 hours."
      : `${found.windows === 1 ? "One window has" : `${count(found.windows)} windows have`} all ${count(found.solved)} snapshots${found.settings.grouped_hours.mode === "off" ? "" : ", once they are grouped"}.`;
  return (
    <>
      <Setting label="Rolling horizon, snapshots" hint={hint}>
        <Amount
          placeholder="All at once"
          isWhole
          value={horizon}
          onSave={(value) => change({ rolling_horizon: { horizon: value } })}
        />
      </Setting>
      {horizon !== null && (
        <div className="part-of">
          <Setting label="Overlap" hint="So many snapshots of a window are solved again in the next one.">
            <Amount
              placeholder="0"
              isWhole
              value={overlap}
              onSave={(value) => change({ rolling_horizon: { overlap: value } })}
            />
          </Setting>
          {found.windows > 1 && found.expandable > 0 && (
            <p className="warning" role="alert">
              {count(found.expandable)} {found.expandable === 1 ? "component" : "components"} can expand, which a window cannot
              decide. Choose the capacities first: the workflow <em>Large network</em> does both.
            </p>
          )}
        </div>
      )}
    </>
  );
}

const count = (value: number) => value.toLocaleString("en");

const ADVANCED = [
  "include_objective_constant",
  "committable_big_m",
  "objective_scaling",
  "cycle_basis_method",
  "assign_all_duals",
  "consistency_check",
];

function LossSettings({ losses }: { losses: Losses }) {
  const field = (name: Exclude<keyof Losses, "mode">, placeholder: string) => (
    <Amount
      placeholder={placeholder}
      value={losses[name] ?? null}
      isWhole={name.endsWith("segments")}
      onSave={(value) =>
        change({ transmission_losses: { mode: losses.mode, [name]: value } })
      }
    />
  );
  return (
    <div className="part-of">
      {losses.mode === "tangents" ? (
        <Setting label="Segments">{field("segments", "3")}</Setting>
      ) : (
        <>
          <Setting label="Tolerance, MW">{field("atol", "1")}</Setting>
          <Setting label="Tolerance, share of the losses">{field("rtol", "0.1")}</Setting>
          <Setting label="Most segments">{field("max_segments", "20")}</Setting>
        </>
      )}
    </div>
  );
}

type Switch = {
  [K in keyof Settings]: Settings[K] extends boolean
    ? K
    : never;
}[keyof Settings];

const Check = (props: { name: Switch; settings: Settings }) => (
  <input
    data-agent="set_optimization_settings"
    type="checkbox"
    checked={props.settings[props.name]}
    onChange={(e) => void change({ [props.name]: e.target.checked })}
  />
);

/** Saves when one leaves it or presses Enter, and goes back if the server refuses. */
function useTyping(shown: string, save: (typed: string) => Promise<boolean>) {
  const ref = useRef<HTMLInputElement>(null);
  /** What the field had before anyone typed, or what was sent last. */
  const start = useRef(shown);
  const latest = useRef(shown);
  latest.current = shown;
  const found = useNetworkSettings((s) => s.found);
  const isTyped = (field: HTMLInputElement) =>
    field.validity.badInput || field.value.trim() !== start.current;
  const put = (field: HTMLInputElement) => {
    field.value = start.current = latest.current;
  };
  // The server may not have taken it as typed, an undo has taken it back, or the agent has
  // changed it. Only what someone types now stays.
  useEffect(() => {
    const field = ref.current;
    if (field && (field !== document.activeElement || !isTyped(field))) put(field);
  }, [found, shown]);
  return {
    ref,
    defaultValue: shown,
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (e.key === "Enter") e.currentTarget.blur();
      if (e.key === "Escape") put(e.currentTarget);
    },
    onBlur: async ({ currentTarget: field }: React.FocusEvent<HTMLInputElement>) => {
      if (!isTyped(field)) return put(field);
      const typed = field.value.trim();
      const isBad = field.validity.badInput;
      // It is sent, so it does not count as typed any more. The field can still have the
      // cursor, if another window came to the front.
      if (!isBad) start.current = typed;
      if (!isBad && (await save(typed))) return;
      // Unless someone types there again.
      if (field !== document.activeElement || field.value.trim() === typed) put(field);
      else start.current = latest.current;
    },
  };
}

function Amount(props: {
  value: number | null;
  placeholder: string;
  isWhole?: boolean;
  onSave: (value: number | null) => Promise<boolean>;
}) {
  const { value, onSave } = props;
  const typing = useTyping(value === null ? "" : String(value), (typed) =>
    onSave(typed === "" ? null : Number(typed)),
  );
  return (
    <input
      data-agent="set_optimization_settings.grouped_hours set_optimization_settings.rolling_horizon set_optimization_settings.committable_big_m set_optimization_settings.objective_scaling set_optimization_settings.transmission_losses"
      type="number"
      min={0}
      step={props.isWhole ? 1 : "any"}
      placeholder={props.placeholder}
      {...typing}
    />
  );
}

/** One end of the snapshots. An empty field means the end of all. */
function Time({ end, found }: { end: "first" | "last"; found: OptimizationSettings }) {
  const range = found.snapshots;
  // The field shows no seconds, unless there are some.
  const short = (time: string) => (range.are_times ? time.slice(0, 19).replace(/:00$/, "") : time);
  const typing = useTyping(short(found.settings.snapshots[end] ?? range[end]), (typed) =>
    change({ snapshots: { [end]: typed || null } }),
  );
  return (
    <input
      data-agent="set_optimization_settings.snapshots"
      type={range.are_times ? "datetime-local" : "text"}
      {...(range.are_times && { min: short(range.first), max: short(range.last), step: "any" })}
      {...typing}
    />
  );
}

function SolverSettings({ solvers }: { solvers: string[] }) {
  const settings = useSolver();
  const amount = (key: "timeLimit" | "gap" | "threads", placeholder: string) => (
    <input
      data-agent="set_solver_settings.options"
      type="number"
      min={0}
      step="any"
      placeholder={placeholder}
      value={settings[key]}
      onChange={(e) => choose({ [key]: e.target.value })}
    />
  );
  return (
    <section aria-label="Solver">
      <h2>
        Solver
        {isChanged(settings) && (
          <button data-agent="set_solver_settings" className="quiet" onClick={() => choose(DEFAULTS)}>
            Reset
          </button>
        )}
      </h2>
      <p className="muted">
        How to find the solution. This stays in your browser and is the same for all networks.
      </p>
      <Setting label="Solver">
        <select
          data-agent="set_solver_settings.solver"
          value={settings.solver}
          onChange={(e) => choose({ solver: e.target.value })}
        >
          {[...new Set([settings.solver, ...solvers])].map((solver) => (
            <option key={solver} value={solver}>
              {solver === "highs" ? "HiGHS" : solver}
            </option>
          ))}
        </select>
      </Setting>
      {settings.solver === "highs" && (
        <>
          <Setting label="Method">
            <select
              data-agent="set_solver_settings.options"
              value={settings.method}
              onChange={(e) => choose({ method: e.target.value })}
            >
              <option value="">Automatic</option>
              <option value="simplex">Simplex</option>
              <option value="ipm">Interior point</option>
              <option value="pdlp">First order (PDLP)</option>
            </select>
          </Setting>
          <Setting label="Time limit, seconds">{amount("timeLimit", "None")}</Setting>
          <Setting label="Accepted gap, %" hint="Only for whole units.">
            {amount("gap", "0.01")}
          </Setting>
          <Setting label="Threads">{amount("threads", "Automatic")}</Setting>
        </>
      )}
      <Setting label="More options" hint="One per line, with the solver’s own names.">
        <textarea
          data-agent="set_solver_settings.options"
          rows={3}
          placeholder="presolve = off"
          value={settings.others}
          onChange={(e) => choose({ others: e.target.value })}
        />
      </Setting>
    </section>
  );
}

const Setting = (props: { label: string; hint?: string; children: ReactNode }) => (
  <label>
    <span>
      {props.label}
      {props.hint && <small>{props.hint}</small>}
    </span>
    {props.children}
  </label>
);

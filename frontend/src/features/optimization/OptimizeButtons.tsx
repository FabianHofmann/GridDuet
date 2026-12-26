import { CircleStop, SlidersHorizontal, Zap } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { callAction } from "../../core/api";
import { useCommands } from "../../core/commands";
import { withKeys } from "../../core/keys";
import { useRequest } from "../../core/opened";
import { useTold } from "../../core/view";
import { act, showError, useStore } from "../../core/store";
import { optimize } from "./run";
import { DEFAULTS, fromArguments, load, store, toArguments, type Settings } from "./settings";
import "./optimization.css";

export function OptimizeButtons() {
  const running = useStore((s) => s.session!.optimization?.status === "running");
  const [settings, setSettings] = useState(load);
  const dialog = useRef<HTMLDialogElement>(null);
  useRequest("set_solver_settings", (request) => {
    const next = fromArguments(request);
    setSettings(next);
    store(next);
  });
  useTold("solver_settings", toArguments(settings));
  // data-agent: optimize cancel_optimization set_solver_settings
  useCommands([
    {
      title: "Optimize",
      section: "Network",
      words: "solve run",
      // Without Shift, it adds the entry of a list that has the cursor to the selection.
      keys: ["Mod+Shift+Enter"],
      notInFields: true,
      isDisabled: running,
      run: optimize,
    },
    {
      title: "Cancel the optimization",
      section: "Network",
      words: "stop",
      isDisabled: !running,
      run: () => act("cancel_optimization"),
    },
    {
      title: "Solver settings …",
      section: "Network",
      words: "options",
      run: () => dialog.current?.showModal(),
    },
  ]);
  const isChanged = JSON.stringify(settings) !== JSON.stringify(DEFAULTS);
  return (
    <>
      <button
        data-agent="step"
        className="quiet icon"
        aria-label="Solver settings"
        title={isChanged ? "Solver settings (changed)" : "Solver settings"}
        data-changed={isChanged}
        onClick={() => dialog.current?.showModal()}
      >
        <SlidersHorizontal />
      </button>
      {running ? (
        <button data-agent="cancel_optimization" onClick={() => act("cancel_optimization")}>
          <CircleStop /> Cancel
        </button>
      ) : (
        <button data-agent="optimize" className="primary" title={withKeys("Optimize", "Mod+Shift+Enter")} onClick={optimize}>
          <Zap /> Optimize
        </button>
      )}
      <dialog ref={dialog} aria-label="Solver settings">
        <SettingsForm
          settings={settings}
          onChange={(next) => {
            setSettings(next);
            store(next);
          }}
        />
        <div className="actions">
          <button data-agent="step" className="primary" onClick={() => dialog.current?.close()}>
            Done
          </button>
          <button
            data-agent="set_solver_settings"
            disabled={!isChanged}
            onClick={() => {
              setSettings(DEFAULTS);
              store(DEFAULTS);
            }}
          >
            Reset
          </button>
        </div>
      </dialog>
    </>
  );
}

function SettingsForm(props: { settings: Settings; onChange: (next: Settings) => void }) {
  const { settings, onChange } = props;
  const [solvers, setSolvers] = useState<string[]>([]);
  useEffect(() => {
    callAction("list_solvers").then(setSolvers).catch(showError);
  }, []);
  const set = (change: Partial<Settings>) => onChange({ ...settings, ...change });
  const amount = (key: "timeLimit" | "gap" | "threads", placeholder: string) => (
    <input
      data-agent="set_solver_settings.options"
      type="number"
      min={0}
      step="any"
      placeholder={placeholder}
      value={settings[key]}
      onChange={(e) => set({ [key]: e.target.value })}
    />
  );

  return (
    <div className="settings">
      <h2>Solver settings</h2>
      <Setting label="Solver">
        <select data-agent="set_solver_settings.solver" value={settings.solver} onChange={(e) => set({ solver: e.target.value })}>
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
            <select data-agent="set_solver_settings.options" value={settings.method} onChange={(e) => set({ method: e.target.value })}>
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
      <Setting
        label="Let units be partly on"
        hint="Faster with unit commitment, and the results have prices."
      >
        <input
          data-agent="set_solver_settings.linearized_unit_commitment"
          type="checkbox"
          checked={settings.linearized}
          onChange={(e) => set({ linearized: e.target.checked })}
        />
      </Setting>
      <Setting label="More options" hint="One per line, with the solver’s own names.">
        <textarea
          data-agent="set_solver_settings.options"
          rows={3}
          placeholder="presolve = off"
          value={settings.others}
          onChange={(e) => set({ others: e.target.value })}
        />
      </Setting>
    </div>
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

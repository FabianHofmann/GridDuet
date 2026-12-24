import { CircleStop, SlidersHorizontal, Zap } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { callAction } from "../../core/api";
import { act, showError, useStore } from "../../core/store";
import { DEFAULTS, load, store, toArguments, type Settings } from "./settings";
import "./optimization.css";

export function OptimizeButtons() {
  const running = useStore((s) => s.session!.optimization?.status === "running");
  const [settings, setSettings] = useState(load);
  const dialog = useRef<HTMLDialogElement>(null);
  const isChanged = JSON.stringify(settings) !== JSON.stringify(DEFAULTS);
  return (
    <>
      <button
        className="quiet icon"
        aria-label="Solver settings"
        title={isChanged ? "Solver settings (changed)" : "Solver settings"}
        data-changed={isChanged}
        onClick={() => dialog.current?.showModal()}
      >
        <SlidersHorizontal />
      </button>
      {running ? (
        <button onClick={() => act("cancel_optimization")}>
          <CircleStop /> Cancel
        </button>
      ) : (
        <button className="primary" onClick={() => act("optimize", toArguments(settings))}>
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
          <button className="primary" onClick={() => dialog.current?.close()}>
            Done
          </button>
          <button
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
        <select value={settings.solver} onChange={(e) => set({ solver: e.target.value })}>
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
            <select value={settings.method} onChange={(e) => set({ method: e.target.value })}>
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
          type="checkbox"
          checked={settings.linearized}
          onChange={(e) => set({ linearized: e.target.checked })}
        />
      </Setting>
      <Setting label="More options" hint="One per line, with the solver’s own names.">
        <textarea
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

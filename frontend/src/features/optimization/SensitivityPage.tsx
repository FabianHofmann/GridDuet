import { CircleStop, GitCompareArrows, Plus, Repeat, X } from "lucide-react";
import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import { inWords } from "../../ui/AttributeName";
import { solvedRuns } from "../../core/cases";
import type { Run, RunSensitivityArgs, Sensitivity, SweepInfo } from "../../core/generated";
import { openPanel } from "../../core/opened";
import { act, loadSchema, settled, showError, useStore } from "../../core/store";
import { withUnsaved } from "../../core/unsaved";
import { useTold } from "../../core/view";
import { format, formatShort } from "../../ui/scale";
import { toArguments, useSolver } from "./settings";
import { formOf, MOST_VALUES, nameOf, numbersOf, setForm, spread, startOf, subjectsOf, useForms, usualAttribute, useTaken, valueNow, withChange, type Change, type Form } from "./sweep";
import "./sensitivity.css";

const CHANGES: Record<Change, string> = { set: "Set to", multiply: "Multiply by", add: "Add" };

/** Optimizes several times, with another value of one input each time. */
export function SensitivityPage() {
  const network = useStore((s) => s.session!.network.id);
  const sensitivity = useStore((s) => s.session!.sensitivity);
  const isRunning = useStore((s) => ["queued", "running"].includes(s.session!.optimization?.status ?? ""));
  const run = useStore((s) => s.session!.optimization);
  const scenario = useStore((s) => s.session!.parts.scenario);
  const items = useStore((s) => s.items);
  /** After a switch to another network, its components come a moment later. */
  const isLoaded = useStore((s) => s.itemsOf === s.session!.network.id) && items.length > 0;
  const selection = useStore((s) => s.session!.selection);
  const schemas = useStore((s) => s.schemas);
  const kept = useForms((s) => s[network]);
  const [added, setAdded] = useState<string | null>(null);

  const subjects = subjectsOf(items, selection, sensitivity);
  const subject = subjects.find(({ key }) => key === kept?.subject) ?? subjects[0];
  const type = subject?.type;
  const schema = type && schemas[type];
  useEffect(() => {
    if (type && !schema) void loadSchema(type);
  }, [type, schema]);
  // What was run last, also by the agent, is what one changes next.
  const last = sensitivity?.id ?? null;
  useEffect(() => {
    if (!sensitivity || (useTaken.getState()[network] ?? 0) >= sensitivity.id || !isLoaded) return;
    useTaken.setState({ [network]: last! });
    const form = formOf(sensitivity, subjects, items);
    if (form && (!kept || !isSameRun(kept, form))) setForm(network, form);
  }, [network, last, isLoaded]);

  const attributes = schema ? numbersOf(schema) : [];
  const has = (name: string | undefined) => attributes.some((one) => one.name === name);
  const isKept = kept !== undefined && kept.subject === subject?.key && has(kept.attribute);
  const attributeName = !subject ? "" : isKept ? kept.attribute : usualAttribute(subject.type, attributes);
  const attribute = attributes.find(({ name }) => name === attributeName);
  const now = subject ? valueNow(subject, attribute, items) : null;
  const form = !subject || !attribute ? null : isKept ? kept : startOf(subject, attributeName, now);
  const present = form === null ? null : form.change === "set" ? now : form.change === "multiply" ? 1 : 0;

  const question: RunSensitivityArgs | null =
    form && subject ? { type: subject.type, attribute: form.attribute, change: form.change, values: form.values, names: subject.names } : null;
  useTold("sensitivity", question ?? undefined);

  if (!subject)
    return (
      <div className="sensitivity">
        <h2>Sensitivity</h2>
        <p className="muted">The network has nothing to vary yet. Add components or a limit first.</p>
      </div>
    );

  const change = (next: Partial<Form>) => form && setForm(network, { ...form, ...next });
  const ends = (next: Partial<Pick<Form, "from" | "to" | "count">>) => {
    if (!form) return;
    const all = { ...form, ...next };
    const isTyped = [all.from, all.to, all.count].every((text) => text.trim() !== "");
    change({ ...next, values: isTyped ? spread(Number(all.from), Number(all.to), Number(all.count)) : [] });
  };
  const addValue = () => {
    const value = Number(added);
    if (form && added?.trim() && Number.isFinite(value) && !form.values.includes(value)) {
      const isFalling = form.values.length > 1 && form.values[0]! > form.values.at(-1)!;
      change({ values: [...form.values, value].sort((a, b) => (isFalling ? b - a : a - b)) });
    }
    setAdded(null);
  };
  const start = () =>
    question &&
    withUnsaved("Run the sensitivity", async () => {
      if (await settled()) await act("run_sensitivity", { ...question, ...toArguments(useSolver.getState()) });
    });
  const lastForm = sensitivity && formOf(sensitivity, subjects, items);
  const isAgain = Boolean(form && lastForm && isSameRun(form, lastForm));
  const isOwnRun = isRunning && run?.batch === sensitivity?.id && sensitivity !== null;
  /** One that could not start has left no runs to say so. */
  const isRefused = run?.status === "failed" && run.kind === "sensitivity" && run.batch !== sensitivity?.id;
  const count = form?.values.length ?? 0;
  const problem = count < 2 ? "Give at least two values." : count > MOST_VALUES ? `At most ${MOST_VALUES} values.` : null;

  return (
    <div className="sensitivity">
      <h2>Sensitivity</h2>
      <p className="muted">
        Optimize several times, with one value changed each time. Your network stays as it is, and each run becomes a case.
      </p>
      {form && (
        <>
          <div className="sweep-form">
            <label>
              Vary
              <select
                data-agent="run_sensitivity.names"
                value={subject.key}
                onChange={(e) => {
                  const next = subjects.find(({ key }) => key === e.target.value)!;
                  const known = schemas[next.type];
                  const numbers = known ? numbersOf(known) : [];
                  const name = usualAttribute(next.type, numbers);
                  const value = valueNow(next, numbers.find((one) => one.name === name), items);
                  setForm(network, startOf(next, name, value));
                }}
              >
                {subjects.map(({ key, label }) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Value
              <select
                data-agent="run_sensitivity.attribute"
                value={form.attribute}
                onChange={(e) => {
                  const next = attributes.find(({ name }) => name === e.target.value);
                  setForm(network, withChange({ ...form, attribute: e.target.value }, form.change, valueNow(subject, next, items)));
                }}
              >
                {attributes.map((one) => (
                  <option key={one.name} value={one.name}>
                    {[inWords(one), one.unit].filter(Boolean).join(", ")}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Change
              <select
                data-agent="run_sensitivity.change"
                value={form.change}
                onChange={(e) => setForm(network, withChange(form, e.target.value as Change, now))}
              >
                {(Object.keys(CHANGES) as Change[]).map((key) => (
                  <option key={key} value={key}>
                    {CHANGES[key]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              From
              <input data-agent="run_sensitivity.values" type="number" step="any" value={form.from} onChange={(e) => ends({ from: e.target.value })} />
            </label>
            <label>
              To
              <input data-agent="run_sensitivity.values" type="number" step="any" value={form.to} onChange={(e) => ends({ to: e.target.value })} />
            </label>
            <label>
              Runs
              <input
                data-agent="run_sensitivity.values"
                type="number"
                min={2}
                max={MOST_VALUES}
                value={form.count}
                onChange={(e) => ends({ count: e.target.value })}
              />
            </label>
          </div>
          <ul className="sweep-values" aria-label="Values">
            {form.values.map((value) => (
              <li key={value} data-now={value === present}>
                {nameOf(form.change, value)}
                {value === present && <small>now</small>}
                <button
                  data-agent="run_sensitivity.values"
                  className="quiet icon"
                  aria-label={`Leave out ${nameOf(form.change, value)}`}
                  title="Leave out"
                  onClick={() => change({ values: form.values.filter((one) => one !== value) })}
                >
                  <X />
                </button>
              </li>
            ))}
            <li className="add">
              {added === null ? (
                <button data-agent="run_sensitivity.values" className="quiet" onClick={() => setAdded("")}>
                  <Plus /> Value
                </button>
              ) : (
                <input
                  data-agent="run_sensitivity.values"
                  type="number"
                  step="any"
                  autoFocus
                  aria-label="Another value"
                  value={added}
                  onChange={(e) => setAdded(e.target.value)}
                  onBlur={addValue}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") addValue();
                    if (e.key !== "Escape") return;
                    e.stopPropagation();
                    setAdded(null);
                  }}
                />
              )}
            </li>
          </ul>
          {present !== null && count > 1 && !form.values.includes(present) && (
            <p className="muted">
              None of these is the value that the network has now, {nameOf(form.change, present)}.{" "}
              <button
                data-agent="run_sensitivity.values"
                className="link"
                onClick={() => {
                  const isFalling = form.values[0]! > form.values.at(-1)!;
                  change({ values: [...form.values, present].sort((a, b) => (isFalling ? b - a : a - b)) });
                }}
              >
                Add it to compare with it
              </button>
            </p>
          )}
          <div className="sweep-go">
            {isOwnRun ? (
              <button data-agent="cancel_optimization" onClick={() => act("cancel_optimization")}>
                <CircleStop /> Cancel
              </button>
            ) : (
              <button data-agent="run_sensitivity" className="primary" disabled={isRunning || problem !== null} onClick={() => void start()}>
                <Repeat /> {isAgain ? "Run again" : `Run ${count} optimizations`}
              </button>
            )}
            <span className="muted" role="status">
              {problem ?? (isOwnRun && run?.status === "queued" ? run.message : isAgain && sensitivity ? `${outcomeOf(sensitivity)} Uses the same settings and solver as Optimize.` : before(run))}
            </span>
          </div>
          {isRefused && <p className="failed">{run.message}</p>}
          {scenario !== null && <p className="muted">The value changes in all scenarios. The agent can change it in one of them.</p>}
        </>
      )}
      {sensitivity && <Runs sensitivity={sensitivity} />}
    </div>
  );
}

const isSameRun = (a: Form, b: Form) =>
  a.subject === b.subject && a.attribute === b.attribute && a.change === b.change && JSON.stringify(a.values) === JSON.stringify(b.values);

/** How long it may take, from the last run. */
function before(run: Run | null): string {
  const same = "Uses the same settings and solver as Optimize.";
  const each = run?.finished && run.status === "solved" ? (Date.parse(run.finished) - Date.parse(run.started)) / 1000 / run.steps.length : null;
  if (each === null) return `One after the other. ${same}`;
  const time = each < 1.5 ? "about 1 second" : each < 90 ? `about ${Math.round(each)} seconds` : `about ${Math.round(each / 60)} minutes`;
  return `One after the other, ${time} each, like the last run. ${same}`;
}

/** What came of the runs, such as `6 solved, 1 without a solution.` */
function outcomeOf({ runs }: SweepInfo): string {
  const count = (status: SweepInfo["runs"][number]["status"]) => runs.filter((run) => run.status === status).length;
  const at = runs.findIndex(({ status }) => status === "running" || status === "waiting");
  if (at >= 0) return `Run ${at + 1} of ${runs.length}.`;
  const parts = [
    count("solved") === runs.length ? `All ${runs.length} solved` : `${count("solved")} solved`,
    count("failed") > 0 && `${count("failed")} without a solution`,
    count("cancelled") > 0 && `${count("cancelled")} not run`,
  ];
  return `${parts.filter(Boolean).join(", ")}.`;
}

const amount = (value: unknown, digits?: number) =>
  typeof value === "number" ? (digits === undefined ? formatShort(value) : format(value, digits)) : value === "inf" ? "∞" : "–";

/** The change of the cost, compared with the present value or else with the first run. */
function changeOf(cost: unknown, first: unknown): string {
  if (typeof cost !== "number" || typeof first !== "number" || first === 0 || cost === first) return "–";
  const share = (100 * (cost - first)) / Math.abs(first);
  return `${share >= 0 ? "+" : "−"}${format(Math.abs(share), 1)} %`;
}

/** The main results of each run beside each other. */
function Runs({ sensitivity }: { sensitivity: SweepInfo }) {
  const results = useStore((s) => s.session!.results?.id ?? null);
  const shown = useStore((s) => s.session!.results?.run ?? null);
  const currency = useStore((s) => s.session!.currency);
  const [data, setData] = useState<Sensitivity | null>(null);
  const version = JSON.stringify([sensitivity, results]);
  useEffect(() => {
    let isCurrent = true;
    callAction("get_sensitivity").then((next) => isCurrent && setData(next), showError);
    return () => {
      isCurrent = false;
    };
  }, [version]);
  if (!data) return null;
  const { title, unit, now, technology, tighter, emissions_of, outdated, is_apart } = data;
  const solved = solvedRuns(sensitivity);
  const reference = data.results.find(({ name }) => name === now && solved.includes(name)) ?? data.results.find(({ name }) => solved.includes(name));
  const hasShadow = data.results.some(({ shadow_price }) => shadow_price !== null);
  const each = unit === "t" ? "tonne" : unit || "unit";
  const columns = 3 + Number(hasShadow) + Number(technology !== null) + Number(emissions_of !== null);
  const all = reference ? [reference.name, ...solved.filter((name) => name !== reference.name)] : solved;
  const current = shown ?? (is_apart ? null : now);
  return (
    <section aria-label="Runs">
      <div className="sweep-head">
        <h3>Runs</h3>
        {solved.length > 1 && (
          <button
            data-agent="show_cases.runs"
            className="link"
            onClick={async () => {
              if (await act("show_cases", { runs: all })) openPanel("statistics");
            }}
          >
            <GitCompareArrows /> Compare the cases in Statistics
          </button>
        )}
      </div>
      {outdated && <p className="muted">The network has changed since these runs. Run them again to see what follows from it.</p>}
      <table>
        <thead>
          <tr>
            <th>{[title, unit].filter(Boolean).join(", ")}</th>
            <th className="number">
              Total cost
              {currency && <small>{currency}</small>}
            </th>
            <th className="number">
              Change
              {reference && <small>from {reference.name === now && !outdated ? "now" : reference.name}</small>}
            </th>
            <th className="number">
              Mean price
              <small>per {data.price_unit}</small>
            </th>
            {hasShadow && (
              <th className="number" title="What the last unit of the limit is worth, also called its shadow price">
                One {each} {tighter === "more" ? "more" : "less"}
                <small>costs</small>
              </th>
            )}
            {technology && (
              <th className="number">
                {technology.label}
                <small>{technology.unit}</small>
              </th>
            )}
            {emissions_of !== null && (
              <th className="number" title={`What counts for ${emissions_of}`}>
                {data.emissions_label}
                {data.emissions_unit && <small>{data.emissions_unit}</small>}
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {data.results.map((run) => (
            <tr key={run.name} data-now={run.name === now && !outdated} aria-selected={run.name === current}>
              <td>
                {run.status === "solved" ? (
                  <button data-agent="show_cases.runs" className="link" title="Show it in all views" onClick={() => void act("show_cases", { runs: [run.name] })}>
                    {run.name}
                  </button>
                ) : (
                  run.name
                )}
                {run.name === now && !outdated && <small className="muted"> now</small>}
              </td>
              {run.status === "solved" ? (
                <>
                  <td className="number">{amount(run.total_cost, 0)}</td>
                  <td className="number">{changeOf(run.total_cost, reference?.total_cost)}</td>
                  <td className="number">{amount(run.price, 1)}</td>
                  {hasShadow && <td className="number">{amount(run.shadow_price)}</td>}
                  {technology && <td className="number">{amount(run.capacity, 0)}</td>}
                  {emissions_of !== null && <td className="number">{amount(run.emissions, 0)}</td>}
                </>
              ) : run.status === "failed" ? (
                <td colSpan={columns} className="failed">
                  {run.message}{" "}
                  <button data-agent="open_panel.panel" className="link" onClick={() => openPanel("solver")}>
                    Show the solver log
                  </button>
                </td>
              ) : (
                <td colSpan={columns} className="muted">
                  {run.status === "running" ? "Running …" : run.status === "waiting" ? "Waiting" : "Not run"}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {solved.length > 0 && <p className="muted">Click a run to show it in all views.</p>}
    </section>
  );
}

import { CircleStop, GitCompareArrows, Plus, Undo2, Workflow, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { callAction } from "../../core/api";
import { solvedRuns } from "../../core/cases";
import { CATALOGUE } from "../../core/catalogue";
import type { Item, OptimizationSettings, Recipe, WorkflowInfo, WorkflowResults } from "../../core/generated";
import { openPanel } from "../../core/opened";
import { act, inputsVersion, loadSchema, showError, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { inWords } from "../../ui/AttributeName";
import { format } from "../../ui/scale";
import { useNetworkSettings } from "./network";
import { runWorkflow } from "./run";
import { numbersOf, subjectsOf, usualAttribute } from "./sweep";
import {
  capacitiesOf,
  changesOf,
  freeName,
  holdsVoltage,
  keepsDispatch,
  renamed,
  TEMPLATES,
  toArguments,
  withCapacities,
  withChange,
  withDispatch,
  withKind,
  without,
  withoutChange,
  withVoltage,
  type Capacities,
  type Change,
  type Stage,
} from "./workflow";
import "./sensitivity.css";
import "./workflow.css";

/** A chain of optimizations and power flows, where each stage starts from what an earlier one has found. */
export function WorkflowPage() {
  const notes = useStore((s) => s.session!.notes_id);
  const inputs = useStore((s) => inputsVersion(s.session!));
  const last = useStore((s) => s.session!.workflow);
  const run = useStore((s) => s.session!.optimization);
  const [recipe, setRecipe] = useState<Recipe | null>(null);
  const [isText, setText] = useState(false);
  useEffect(() => {
    let isCurrent = true;
    callAction("get_workflow", { results: false }).then((next) => isCurrent && setRecipe(next), showError);
    return () => {
      isCurrent = false;
    };
  }, [notes, inputs]);
  useTold("workflow", recipe ? { stages: recipe.stages, shows_yaml: isText } : undefined);
  if (!recipe) return null;

  const stages = recipe.stages as unknown as Stage[];
  const save = (next: Stage[]) => act("set_workflow", toArguments(next));
  const isBusy = ["queued", "running"].includes(run?.status ?? "");
  const isOwnRun = isBusy && run?.kind === "workflow";
  const isRefused = run?.status === "failed" && run.kind === "workflow" && run.batch !== last?.id;

  return (
    <div className="sensitivity workflow">
      <h2>
        Workflow
        <span className="tools">
          {recipe.can_undo && (
            <button data-agent="set_workflow.undo" className="quiet" title="Undo the last change of the workflow" onClick={() => void act("set_workflow", { undo: true })}>
              <Undo2 /> Undo
            </button>
          )}
          <button data-agent="set_workflow.yaml" className="quiet" aria-pressed={isText} onClick={() => setText(!isText)}>
            {isText ? "Show the stages" : "Edit as YAML"}
          </button>
        </span>
      </h2>
      <p className="muted">
        Optimize in several stages, each with what the one before has found. Your network stays as it is, and each stage becomes a case.
      </p>
      {isText ? (
        <Text key={recipe.yaml} yaml={recipe.yaml} />
      ) : stages.length === 0 ? (
        <Templates onChoose={save} />
      ) : (
        <>
          <ol className="stages">
            {stages.map((_, i) => (
              <StageCard key={i} stages={stages} at={i} startsFrom={recipe.starts_from} onSave={save} />
            ))}
          </ol>
          <button
            data-agent="set_workflow"
            className="quiet add-stage"
            onClick={() => void save([...stages, withCapacities({ name: freeName(stages) }, "set")])}
          >
            <Plus /> Stage
          </button>
        </>
      )}
      {recipe.problem && <p className="failed">{recipe.problem}</p>}
      {stages.length > 0 && !isText && (
        <div className="sweep-go">
          {isOwnRun ? (
            <button data-agent="cancel_optimization" onClick={() => act("cancel_optimization")}>
              <CircleStop /> Cancel
            </button>
          ) : (
            <button data-agent="run_workflow" className="primary" disabled={isBusy || recipe.problem !== null} onClick={() => void runWorkflow()}>
              <Workflow /> Run {stages.length === 1 ? "1 stage" : `${stages.length} stages`}
            </button>
          )}
          <span className="muted" role="status">
            {isOwnRun ? (run!.status === "queued" ? run!.message : progressOf(last)) : "Uses the same settings and solver as Optimize."}
          </span>
        </div>
      )}
      {isRefused && <p className="failed">{run.message}</p>}
      {last && <Results last={last} />}
    </div>
  );
}

function progressOf(last: WorkflowInfo | null) {
  const at = last?.runs.findIndex(({ status }) => status === "running") ?? -1;
  return at < 0 ? "Starting …" : `Stage ${at + 1} of ${last!.runs.length}: ${last!.runs[at]!.name}`;
}

const Templates = ({ onChoose }: { onChoose: (stages: Stage[]) => void }) => (
  <div className="templates">
    {TEMPLATES.map(({ title, hint, stages }) => (
      <button data-agent="set_workflow" key={title} onClick={() => onChoose(stages)}>
        <strong>{title}</strong>
        <small className="muted">{hint}</small>
      </button>
    ))}
  </div>
);

interface CardProps {
  stages: Stage[];
  at: number;
  startsFrom: (string | null)[];
  onSave: (stages: Stage[]) => Promise<boolean>;
}

function StageCard({ stages, at, startsFrom, onSave }: CardProps) {
  const stage = stages[at]!;
  const isFlow = stage.run === "power_flow";
  const isFirst = at === 0;
  const settings = useNetworkSettings((s) => s.found);
  const set = (next: Stage) => onSave(stages.map((one, i) => (i === at ? next : one)));
  const capacities = capacitiesOf(stage);
  return (
    <li className="stage" aria-label={stage.name}>
      <header>
        <Typed
          label="Name of the stage"
          value={stage.name}
          onSave={async (name) => {
            const next = renamed(stages, at, name);
            return next !== null && onSave(next);
          }}
        />
        <select
          data-agent="set_workflow.stages"
          aria-label="What it does"
          value={stage.run ?? "optimize"}
          onChange={(e) => void set(withKind(stage, e.target.value as "optimize" | "power_flow", isFirst))}
        >
          <option value="optimize">Optimization</option>
          <option value="power_flow">Power flow</option>
        </select>
        <button
          data-agent="set_workflow.stages"
          className="quiet icon"
          aria-label={`Remove ${stage.name}`}
          title="Remove"
          onClick={() => void onSave(without(stages, at, startsFrom))}
        >
          <X />
        </button>
      </header>
      <div className="sweep-form">
        {at > 1 && (
          <label>
            Starts from
            <select
              data-agent="set_workflow.stages"
              value={startsFrom[at] ?? ""}
              onChange={(e) => {
                const { after: _, ...rest } = stage;
                void set(e.target.value === stages[at - 1]!.name ? rest : { ...rest, after: e.target.value });
              }}
            >
              {stages.slice(0, at).map(({ name }) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
        )}
        {!isFirst && !isFlow && (
          <label>
            Capacities
            <select
              data-agent="set_workflow.stages"
              value={capacities}
              onChange={(e) => void set(withCapacities(stage, e.target.value as Exclude<Capacities, "own">))}
            >
              <option value="again">Choose them again</option>
              <option value="set">Keep those of {startsFrom[at]}</option>
              <option value="min">At least those of {startsFrom[at]}</option>
              {capacities === "own" && (
                <option value="own" disabled>
                  As in the YAML
                </option>
              )}
            </select>
          </label>
        )}
        {!isFlow && settings && <Window stage={stage} settings={settings} onSave={set} />}
      </div>
      {isFlow && (
        <div className="checks">
          {!isFirst && (
            <label>
              <input
                data-agent="set_workflow.stages"
                type="checkbox"
                checked={keepsDispatch(stage)}
                onChange={(e) => void set(withDispatch(stage, e.target.checked))}
              />
              Use the dispatch of {startsFrom[at]}
            </label>
          )}
          <label>
            <input
              data-agent="set_workflow.stages"
              type="checkbox"
              checked={holdsVoltage(stage)}
              onChange={(e) => void set(withVoltage(stage, e.target.checked))}
            />
            Generators hold the voltage at their bus
          </label>
        </div>
      )}
      <Changes stage={stage} onSave={set} />
      {(stage.overrides?.length ?? 0) > 0 && <p className="muted">It has custom constraints of its own. See them in the YAML.</p>}
    </li>
  );
}

/** A field that saves when one leaves it or presses Enter, and goes back if the server refuses. */
function Typed(props: { label: string; value: string; type?: string; min?: string; max?: string; onSave: (value: string) => Promise<boolean> }) {
  const { label, value, onSave, ...attributes } = props;
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current && ref.current !== document.activeElement) ref.current.value = value;
  }, [value]);
  return (
    <input
      ref={ref}
      data-agent="set_workflow.stages"
      aria-label={label}
      defaultValue={value}
      step="any"
      {...attributes}
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
        if (e.key === "Escape") e.currentTarget.value = value;
      }}
      onBlur={async ({ currentTarget: field }) => {
        const typed = field.value.trim();
        if (typed !== value && !(await onSave(typed))) field.value = value;
      }}
    />
  );
}

/** The snapshots that only this stage optimizes. */
function Window({ stage, settings, onSave }: { stage: Stage; settings: OptimizationSettings; onSave: (stage: Stage) => Promise<boolean> }) {
  const range = settings.snapshots;
  const short = (time: string) => (range.are_times ? time.slice(0, 19).replace(/:00$/, "") : time);
  // Without its own, those of the network count.
  const now = stage.options?.snapshots ?? settings.settings.snapshots;
  return (["first", "last"] as const).map((end) => (
    <label key={end}>
      {end === "first" ? "From" : "To"}
      <Typed
        label={end === "first" ? "First snapshot" : "Last snapshot"}
        value={short(now[end] ?? range[end])}
        {...(range.are_times && { type: "datetime-local", min: short(range.first), max: short(range.last) })}
        onSave={(typed) => {
          const { snapshots: _, ...options } = stage.options ?? {};
          const next = { ...now, [end]: typed && typed !== short(range[end]) ? typed : undefined };
          const isAll = !next.first && !next.last;
          const isOwn = !isAll || Object.keys(settings.settings.snapshots).length > 0;
          return onSave({ ...stage, options: isOwn ? { ...options, snapshots: next } : options });
        }}
      />
    </label>
  ));
}

const plural = (type: Item["type"]) => CATALOGUE[type].plural.replaceAll("_", " ");

function wordsOf({ how, type, attribute, names, value }: Change): string {
  const whom = names === null ? `all ${plural(type)}` : names.length === 1 ? names[0] : `${names.length} ${plural(type)}`;
  const to = Array.isArray(value) ? "a time series" : typeof value === "number" ? value.toLocaleString("en", { maximumSignificantDigits: 10 }) : String(value);
  return `${attribute} of ${whom} ${how === "scale" ? "×" : "="} ${to}`;
}

/** What is different in this stage, and in those that start from it. */
function Changes({ stage, onSave }: { stage: Stage; onSave: (stage: Stage) => Promise<boolean> }) {
  const [isAdding, setAdding] = useState(false);
  const changes = changesOf(stage);
  return (
    <>
      <ul className="sweep-values" aria-label="Changes">
        {changes.map((change) => {
          const words = wordsOf(change);
          return (
            <li key={words} title={change.names?.join(", ")}>
              {words}
              <button
                data-agent="set_workflow.stages"
                className="quiet icon"
                aria-label={`Remove ${words}`}
                title="Remove"
                onClick={() => void onSave(withoutChange(stage, change))}
              >
                <X />
              </button>
            </li>
          );
        })}
        {!isAdding && (
          <li className="add">
            <button data-agent="set_workflow.stages" className="quiet" onClick={() => setAdding(true)}>
              <Plus /> Change an input
            </button>
          </li>
        )}
      </ul>
      {isAdding && <NewChange stage={stage} onSave={onSave} onClose={() => setAdding(false)} />}
    </>
  );
}

function NewChange({ stage, onSave, onClose }: { stage: Stage; onSave: (stage: Stage) => Promise<boolean>; onClose: () => void }) {
  const items = useStore((s) => s.items);
  const selection = useStore((s) => s.session!.selection);
  const schemas = useStore((s) => s.schemas);
  // All of a type comes first, and what is demanded is what most stages change.
  const subjects = subjectsOf(items, selection, null).sort((a, b) => Number(b.key === "loads") - Number(a.key === "loads"));
  const [key, setKey] = useState(subjects[0]?.key ?? "");
  const [chosen, setChosen] = useState("");
  const [how, setHow] = useState<Change["how"]>("scale");
  const [value, setValue] = useState("");
  const subject = subjects.find((one) => one.key === key) ?? subjects[0];
  const type = subject?.type;
  const schema = type && schemas[type];
  useEffect(() => {
    if (type && !schema) void loadSchema(type);
  }, [type, schema]);
  if (!subject) return <p className="muted">The network has no inputs yet.</p>;
  const numbers = schema ? numbersOf(schema) : [];
  const switches = schema?.filter(({ kind }) => kind === "boolean") ?? [];
  const attributes = [...numbers, ...switches];
  const attribute = attributes.find(({ name }) => name === chosen)?.name ?? usualAttribute(subject.type, numbers);
  const isSwitch = switches.some(({ name }) => name === attribute);
  const isReady = isSwitch || (value.trim() !== "" && Number.isFinite(Number(value)));
  const add = async () => {
    if (!isReady) return;
    const all = items.filter((item) => item.type === subject.type).map(({ name }) => name);
    const change: Change = {
      how: isSwitch ? "inputs" : how,
      type: subject.type,
      attribute,
      names: subject.names,
      value: isSwitch ? value !== "false" : Number(value),
    };
    if (await onSave(withChange(stage, change, all))) onClose();
  };
  return (
    <form
      data-agent="set_workflow"
      className="sweep-form new-change"
      aria-label="New change"
      onSubmit={(e) => {
        e.preventDefault();
        void add();
      }}
    >
      <label>
        Of
        <select data-agent="set_workflow.stages" value={subject.key} onChange={(e) => setKey(e.target.value)}>
          {subjects.map((one) => (
            <option key={one.key} value={one.key}>
              {one.label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Input
        <select data-agent="set_workflow.stages" value={attribute} onChange={(e) => setChosen(e.target.value)}>
          {attributes.map((one) => (
            <option key={one.name} value={one.name}>
              {[inWords(one), one.unit].filter(Boolean).join(", ")}
            </option>
          ))}
        </select>
      </label>
      {isSwitch ? (
        <label>
          Value
          <select data-agent="set_workflow.stages" value={value === "false" ? "false" : "true"} onChange={(e) => setValue(e.target.value)}>
            <option value="true">Yes</option>
            <option value="false">No</option>
          </select>
        </label>
      ) : (
        <>
          <label>
            Change
            <select data-agent="set_workflow.stages" value={how} onChange={(e) => setHow(e.target.value as Change["how"])}>
              <option value="scale">Multiply by</option>
              <option value="inputs">Set to</option>
            </select>
          </label>
          <label>
            Value
            <input data-agent="set_workflow.stages" type="number" step="any" autoFocus value={value} onChange={(e) => setValue(e.target.value)} />
          </label>
        </>
      )}
      <div className="buttons">
        <button data-agent="set_workflow" className="primary" disabled={!isReady}>
          Add
        </button>
        <button data-agent="set_workflow" type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}

/** The whole recipe as text, which the Python package reads, too. */
function Text({ yaml }: { yaml: string }) {
  const [text, setText] = useState(yaml);
  const isChanged = text !== yaml;
  return (
    <div className="recipe">
      <textarea
        data-agent="set_workflow.yaml"
        aria-label="The workflow as YAML"
        spellCheck={false}
        rows={Math.max(12, text.split("\n").length + 1)}
        placeholder={"stages:\n  - name: expansion\n  - name: dispatch\n    handover: {p_nom: set}"}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="buttons">
        <button data-agent="set_workflow.yaml" className="primary" disabled={!isChanged} onClick={() => void act("set_workflow", { yaml: text })}>
          Save
        </button>
        <button data-agent="set_workflow.yaml" disabled={!isChanged} onClick={() => setText(yaml)}>
          Discard
        </button>
        <span className="muted">It also runs in Python, with the package pypsa_workflows.</span>
      </div>
    </div>
  );
}

const amount = (value: unknown, digits = 0) => (typeof value === "number" ? format(value, digits) : "–");

/** The main results of each stage beside each other. */
function Results({ last }: { last: WorkflowInfo }) {
  const results = useStore((s) => s.session!.results?.id ?? null);
  const shown = useStore((s) => s.session!.results?.run ?? null);
  const currency = useStore((s) => s.session!.currency);
  const [data, setData] = useState<WorkflowResults | null>(null);
  const version = JSON.stringify([last, results]);
  useEffect(() => {
    let isCurrent = true;
    callAction("get_workflow").then((next) => isCurrent && setData(next.last), showError);
    return () => {
      isCurrent = false;
    };
  }, [version]);
  if (!data) return null;
  const solved = solvedRuns(last);
  const current = shown ?? (data.is_apart ? null : data.now);
  return (
    <section aria-label="Results of the stages">
      <div className="sweep-head">
        <h3>Results</h3>
        {solved.length > 1 && (
          <button
            data-agent="show_cases.runs"
            className="link"
            onClick={async () => {
              if (await act("show_cases", { runs: solved })) openPanel("statistics");
            }}
          >
            <GitCompareArrows /> Compare the stages in Statistics
          </button>
        )}
      </div>
      {data.outdated && <p className="muted">The network or the workflow has changed since. Run it again to see what follows from it.</p>}
      <table>
        <thead>
          <tr>
            <th>Stage</th>
            <th className="number">
              Total cost
              {currency && <small>{currency}</small>}
            </th>
            <th className="number">
              New capacity
              <small>MW</small>
            </th>
            <th className="number">
              Demand
              <small>MWh</small>
            </th>
            <th className="number">
              Generation
              <small>MWh</small>
            </th>
            <th className="number">
              Mean price
              <small>per {data.price_unit}</small>
            </th>
          </tr>
        </thead>
        <tbody>
          {data.results.map((run) => (
            <tr key={run.name} aria-selected={run.name === current}>
              <td>
                {run.status === "solved" ? (
                  <button
                    data-agent="show_cases.runs"
                    className="link"
                    title={`${run.message} Show it in all views`}
                    onClick={() => void act("show_cases", { runs: [run.name] })}
                  >
                    {run.name}
                  </button>
                ) : (
                  run.name
                )}
                {run.status === "solved" && run.run === "power_flow" && <small className="muted">{run.message}</small>}
              </td>
              {run.status === "solved" ? (
                <>
                  <td className="number">{amount(run.total_cost)}</td>
                  <td className="number">{amount(run.capacity_added)}</td>
                  <td className="number">{amount(run.demand)}</td>
                  <td className="number">{amount(run.generation)}</td>
                  <td className="number">{amount(run.price, 1)}</td>
                </>
              ) : (
                <td colSpan={5} className={run.status === "failed" ? "failed" : "muted"}>
                  {run.status === "running" ? "Running …" : run.status === "waiting" ? "Waiting" : run.message || "Not run"}{" "}
                  {run.status === "failed" && (
                    <button data-agent="open_panel.panel" className="link" onClick={() => openPanel("solver")}>
                      Show the solver log
                    </button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {solved.length > 0 && <p className="muted">Click a stage to show it in all views.</p>}
    </section>
  );
}

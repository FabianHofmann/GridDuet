import { CircleStop, GitCompareArrows, Plus, Undo2, Workflow, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { callAction } from "../../core/api";
import { solvedRuns } from "../../core/cases";
import { CATALOGUE } from "../../core/catalogue";
import type { Attribute, Item, OptimizationSettings, Recipe, WorkflowInfo, WorkflowResults } from "../../core/generated";
import { openPanel } from "../../core/opened";
import { act, attempt, inputsVersion, loadSchema, showError, useStore } from "../../core/store";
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
  startsFrom,
  TEMPLATES,
  toArguments,
  withCapacities,
  withChange,
  withDispatch,
  withKind,
  without,
  withoutChange,
  withVoltage,
  keysOf,
  renamedIn,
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
  const saving = useRef(0);
  /** Whether the last change was saved. A run waits for it, so that it is never one of an older recipe. */
  const lastSave = useRef(Promise.resolve(true));
  /** The first name of each renamed stage. Its card stays the same, with the focus and what is typed there. */
  const [firstNames, setFirstNames] = useState<Record<string, string>>({});
  const [isText, setText] = useState(false);
  useEffect(() => {
    let isCurrent = true;
    callAction("get_workflow", { results: false }).then(
      // What is still being saved is newer.
      (next) => isCurrent && saving.current === 0 && setRecipe(next),
      showError,
    );
    return () => {
      isCurrent = false;
    };
  }, [notes, inputs]);
  useTold("workflow", recipe ? { stages: recipe.stages, shows_yaml: isText } : undefined);
  if (!recipe) return null;

  const stages = recipe.stages as unknown as Stage[];
  /** The page shows it at once, so that the next change starts from it. The calls keep their order. */
  const save = async (next: Stage[]): Promise<boolean> => {
    const given = toArguments(next);
    const names = renamedIn(stages, next);
    if (names) setFirstNames({ ...firstNames, [names[1]]: firstNames[names[0]] ?? names[0] });
    setRecipe({ ...recipe, stages: given.stages as unknown as Recipe["stages"] });
    saving.current++;
    let found: Recipe | null = null;
    lastSave.current = attempt(async () => {
      found = await callAction("set_workflow", given);
    });
    const isSaved = await lastSave.current;
    saving.current--;
    if (saving.current > 0) return isSaved;
    lastSave.current = Promise.resolve(true);
    // Without an answer, the page goes back to what the server has.
    if (found) setRecipe(found);
    else callAction("get_workflow", { results: false }).then((kept) => saving.current === 0 && setRecipe(kept), showError);
    return isSaved;
  };
  const keys = keysOf(stages, firstNames);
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
        <Text yaml={recipe.yaml} />
      ) : stages.length === 0 ? (
        <Templates onChoose={save} />
      ) : (
        <>
          <ol className="stages">
            {stages.map((_, i) => (
              <StageCard key={keys[i]} stages={stages} at={i} onSave={save} />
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
      {!isText && stages.some(({ options }) => options?.rolling_horizon?.horizon) && <UnmetDemand />}
      {recipe.problem && <p className="failed">{recipe.problem}</p>}
      {stages.length > 0 && !isText && (
        <div className="sweep-go">
          {isOwnRun ? (
            <button data-agent="cancel_optimization" onClick={() => act("cancel_optimization")}>
              <CircleStop /> Cancel
            </button>
          ) : (
            <button data-agent="run_workflow" className="primary" disabled={isBusy || recipe.problem !== null} onClick={async () => void ((await lastSave.current) && runWorkflow())}>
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

const UNMET = { carrier: "load shedding", price: 10_000 };

/** Capacities from grouped hours can be too small for a single hour, and then a window has no solution. */
function UnmetDemand() {
  const items = useStore((s) => s.items);
  const currency = useStore((s) => s.session!.currency);
  const [isBusy, setBusy] = useState(false);
  const isAllowed = items.some(({ type, values }) => type === "Generator" && /shed|unmet|unserved/i.test(String(values.carrier ?? "")));
  if (isAllowed || !items.some(({ type }) => type === "Load")) return null;
  const allow = async () => {
    setBusy(true);
    const isKnown = items.some(({ type, name }) => type === "Carrier" && name === UNMET.carrier);
    const values = { bus: "{bus}", carrier: UNMET.carrier, p_nom: "{peak_demand}", marginal_cost: UNMET.price };
    await act("create_components", {
      components: [
        ...(isKnown ? [] : [{ type: "Carrier" as const, name: UNMET.carrier, values: { nice_name: "Unmet demand" } }]),
        { type: "Generator", name: `{bus} ${UNMET.carrier}`, values, for_each_bus: { name: "*" } },
      ],
    });
    setBusy(false);
  };
  return (
    <div className="unmet">
      <p className="muted">
        Capacities from grouped hours can be too small for a single hour. Then the dispatch has no solution, unless demand can stay unmet at a high price.
      </p>
      <button data-agent="create_components" disabled={isBusy} title="Adds a generator at each bus with a load. Undo takes it back." onClick={() => void allow()}>
        Allow it for {UNMET.price.toLocaleString("en")} {currency ? `${currency} ` : ""}per MWh
      </button>
    </div>
  );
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
  onSave: (stages: Stage[]) => Promise<boolean>;
}

function StageCard({ stages, at, onSave }: CardProps) {
  const from = startsFrom(stages)[at];
  const stage = stages[at]!;
  const isFlow = stage.run === "power_flow";
  const isFirst = at === 0;
  const settings = useNetworkSettings((s) => s.found);
  const set = (next: Stage) => onSave(stages.map((one, i) => (i === at ? next : one)));
  const capacities = capacitiesOf(stage);
  return (
    <li className="stage" aria-label={stage.name}>
      <div className="stage-head">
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
          onClick={() => void onSave(without(stages, at))}
        >
          <X />
        </button>
      </div>
      <div className="sweep-form">
        {at > 1 && (
          <label>
            Starts from
            <select
              data-agent="set_workflow.stages"
              value={from ?? ""}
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
              <option value="set">Keep those of “{from}”</option>
              <option value="min">At least those of “{from}”</option>
              {capacities === "own" && (
                <option value="own" disabled>
                  As in the YAML
                </option>
              )}
            </select>
          </label>
        )}
        {!isFlow && settings && <Window stage={stage} settings={settings} onSave={set} />}
        {!isFlow && <Smaller stage={stage} onSave={set} />}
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
              Take over the dispatch of “{from}”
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
  /** As the field wants it. A day without an hour is all of its hours. */
  const short = (time: string, end: "first" | "last") => {
    if (!range.are_times) return time;
    const whole = time.length > 10 ? time : `${time.slice(0, 10)}T${end === "first" ? "00:00" : "23:59"}`;
    return whole.slice(0, 19).replace(/(T\d\d:\d\d):00$/, "$1");
  };
  const now = stage.options?.snapshots;
  const { snapshots: _, ...options } = stage.options ?? {};
  const choice = (
    <label key="choice">
      Snapshots
      <select
        data-agent="set_workflow.stages"
        value={now ? "own" : "settings"}
        onChange={(e) =>
          void onSave({ ...stage, options: e.target.value === "own" ? { ...options, snapshots: { first: range.first, last: range.last } } : options })
        }
      >
        <option value="settings">As in the tab Time</option>
        <option value="own">Only some</option>
      </select>
    </label>
  );
  if (!now) return choice;
  const ends = (["first", "last"] as const).map((end) => (
    <label key={end}>
      {end === "first" ? "From" : "To"}
      <Typed
        label={end === "first" ? "First snapshot" : "Last snapshot"}
        value={short(now[end] ?? range[end], end)}
        {...(range.are_times && { type: "datetime-local", min: short(range.first, "first"), max: short(range.last, "last") })}
        onSave={(typed) => onSave({ ...stage, options: { ...options, snapshots: { ...now, [end]: typed || range[end] } } })}
      />
    </label>
  ));
  return [choice, ...ends];
}

/** Grouped hours and a rolling horizon, if they differ from the settings. */
function Smaller({ stage, onSave }: { stage: Stage; onSave: (stage: Stage) => Promise<boolean> }) {
  const { grouped_hours: groups, rolling_horizon: windows, ...options } = stage.options ?? {};
  const rest = { ...options, ...(groups && { grouped_hours: groups }), ...(windows && { rolling_horizon: windows }) };
  const set = (next: Stage["options"]) => onSave({ ...stage, options: { ...rest, ...next } });
  const without = (name: "grouped_hours" | "rolling_horizon") => {
    const { [name]: _, ...others } = rest;
    return onSave({ ...stage, options: others });
  };
  const mode = groups?.mode;
  const horizon = windows?.horizon ?? null;
  /** Whole numbers from 1 on. The server says what is wrong with another one. */
  const number = (typed: string) => (typed === "" ? null : Number(typed));
  return (
    <>
      <label>
        Group hours
        <select
          data-agent="set_workflow.stages"
          value={mode ?? "settings"}
          onChange={(e) => {
            const to = e.target.value;
            if (to === "settings") void without("grouped_hours");
            else if (to === "off") void set({ grouped_hours: { mode: "off" } });
            else if (to === "hours") void set({ grouped_hours: { mode: "hours", hours: 3 } });
            else void set({ grouped_hours: { mode: "segments", segments: 1500 } });
          }}
        >
          <option value="settings">As in the tab Time</option>
          <option value="off">No</option>
          <option value="hours">Blocks of equal length</option>
          <option value="segments">Segments of any length</option>
        </select>
      </label>
      {groups && mode !== undefined && mode !== "off" && (
        <label>
          {mode === "hours" ? "Hours" : "Segments"}
          <Typed
            label={mode === "hours" ? "Hours in each block" : "Number of segments"}
            type="number"
            min="1"
            value={String(groups[mode] ?? "")}
            onSave={(typed) => set({ grouped_hours: { mode, [mode]: number(typed) } })}
          />
        </label>
      )}
      <label>
        Rolling horizon
        <select
          data-agent="set_workflow.stages"
          value={!windows ? "settings" : horizon === null ? "off" : "on"}
          onChange={(e) => {
            const to = e.target.value;
            if (to === "settings") void without("rolling_horizon");
            else void set({ rolling_horizon: to === "off" ? {} : { horizon: 168, overlap: 24 } });
          }}
        >
          <option value="settings">As in the settings</option>
          <option value="off">All at once</option>
          <option value="on">In windows</option>
        </select>
      </label>
      {windows && horizon !== null && (
        <>
          <label>
            Snapshots each
            <Typed
              label="Snapshots in each window"
              type="number"
              min="1"
              value={String(horizon)}
              onSave={(typed) => set({ rolling_horizon: { ...windows, horizon: number(typed) } })}
            />
          </label>
          <label>
            Overlap
            <Typed
              label="Overlap of the windows"
              type="number"
              min="0"
              value={String(windows.overlap ?? 0)}
              onSave={(typed) => set({ rolling_horizon: { ...windows, overlap: number(typed) } })}
            />
          </label>
        </>
      )}
    </>
  );
}

const plural = (type: Item["type"]) => CATALOGUE[type].plural.replaceAll("_", " ");

function wordsOf({ how, type, attribute, names, value }: Change, schema: Attribute[] | undefined): string {
  const whom = names === null ? `all ${plural(type)}` : names.length === 1 ? names[0] : `${names.length} ${plural(type)}`;
  const to = Array.isArray(value) ? "a time series" : typeof value === "number" ? value.toLocaleString("en", { maximumSignificantDigits: 10 }) : String(value);
  const what = schema?.find(({ name }) => name === attribute)?.label ?? attribute;
  return `${what} of ${whom} ${how === "scale" ? "×" : "="} ${to}`;
}

/** What is different in this stage, and in those that start from it. */
function Changes({ stage, onSave }: { stage: Stage; onSave: (stage: Stage) => Promise<boolean> }) {
  const [isAdding, setAdding] = useState(false);
  const changes = changesOf(stage);
  const schemas = useStore((s) => s.schemas);
  const missing = changes.find(({ type }) => !schemas[type])?.type;
  useEffect(() => {
    if (missing) void loadSchema(missing);
  }, [missing]);
  return (
    <>
      <ul className="sweep-values" aria-label="Changes">
        {changes.map((change) => {
          const words = wordsOf(change, schemas[change.type]);
          return (
            <li key={JSON.stringify([change.how, change.type, change.attribute, change.names])} title={change.names?.join(", ")}>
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
  /** What is typed, or null for what the server has. */
  const [typed, setText] = useState<string | null>(null);
  const text = typed ?? yaml;
  const isChanged = text !== yaml;
  /** The recipe that the typed text started from. */
  const [start, setStart] = useState(yaml);
  const isOutdated = isChanged && typed !== null && start !== yaml;
  return (
    <div className="recipe">
      <textarea
        data-agent="set_workflow.yaml"
        aria-label="The workflow as YAML"
        spellCheck={false}
        rows={Math.max(12, text.split("\n").length + 1)}
        placeholder={"stages:\n  - name: expansion\n  - name: dispatch\n    handover: {p_nom: set}"}
        value={text}
        onChange={(e) => {
          if (!isChanged) setStart(yaml);
          setText(e.target.value);
        }}
      />
      {isOutdated && <p className="failed">The workflow has changed since you started to type. Save replaces it, Discard shows it.</p>}
      <div className="buttons">
        <button data-agent="set_workflow.yaml" className="primary" disabled={!isChanged} onClick={async () => {
            if (await act("set_workflow", { yaml: text })) setText((now) => (now === text ? null : now));
          }}>
          Save
        </button>
        <button data-agent="set_workflow.yaml" disabled={!isChanged} onClick={() => setText(null)}>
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

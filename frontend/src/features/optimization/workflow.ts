import type { ComponentType, Settings, SetWorkflowArgs } from "../../core/generated";

type Value = number | boolean | string | number[];
type Patch = Partial<Record<ComponentType, Record<string, Value | Record<string, Value>>>>;
export type Capacities = "again" | "set" | "min" | "own";

/** One optimization or power flow, as the server keeps it: without what is left at its default. */
export interface Stage {
  name: string;
  run?: "optimize" | "power_flow";
  after?: string;
  handover?: Record<string, "set" | "min" | "max" | ComponentType[]>;
  scale?: Patch;
  inputs?: Patch;
  overrides?: Record<string, unknown>[];
  options?: {
    snapshots?: { first?: string | null; last?: string | null };
    grouped_hours?: Settings["grouped_hours"];
    rolling_horizon?: Settings["rolling_horizon"];
  } & Record<string, unknown>;
}

/** For the action, whose types want all types of components. */
export const toArguments = (stages: Stage[]) => ({ stages: stages.map(tidy) }) as unknown as SetWorkflowArgs;

const CAPACITIES = ["p_nom", "s_nom", "e_nom"];
const kept = { p_nom: "set", s_nom: "set", e_nom: "set" } as const;
const HOLD: Patch = { Generator: { control: "PV" } };
const flow = (name: string): Stage => ({ name, run: "power_flow", handover: { p: "set" }, inputs: HOLD });

/** Usual workflows to start from. */
export const TEMPLATES: { title: string; hint: string; stages: Stage[] }[] = [
  {
    title: "Expansion, then dispatch",
    hint: "Choose the capacities first. Then keep them, and test them with other inputs.",
    stages: [{ name: "expansion" }, { name: "dispatch", handover: kept }],
  },
  {
    title: "Dispatch, then power flow",
    hint: "Check the cheapest dispatch with the physics of the grid, with its losses and voltages.",
    stages: [{ name: "dispatch" }, flow("power flow")],
  },
  {
    title: "Expansion, dispatch and power flow",
    hint: "All three, one after the other.",
    stages: [{ name: "expansion" }, { name: "dispatch", handover: kept }, flow("power flow")],
  },
  {
    title: "Large network",
    hint: "Choose the capacities with grouped hours. Then keep them, and find the dispatch window by window. Needs much less memory.",
    stages: [
      { name: "expansion", options: { grouped_hours: { mode: "segments", segments: 1500 }, rolling_horizon: {} } },
      { name: "dispatch", handover: kept, options: { grouped_hours: { mode: "off" }, rolling_horizon: { horizon: 168, overlap: 24 } } },
    ],
  },
];

/** Without parts that say nothing. */
function tidy(stage: Stage): Stage {
  const found: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(stage)) {
    const next = key === "scale" || key === "inputs" ? withoutEmpty(value as Patch) : value;
    if (next == null || (typeof next === "object" && Object.keys(next).length === 0)) continue;
    found[key] = next;
  }
  return found as unknown as Stage;
}

const withoutEmpty = (patch: Patch) => Object.fromEntries(Object.entries(patch).filter(([, entries]) => Object.keys(entries!).length > 0));

/** What a stage does with the capacities of the one before it. */
export function capacitiesOf({ handover = {} }: Stage): Capacities {
  const given = CAPACITIES.map((key) => handover[key]);
  if (given.every((to) => to === undefined)) return "again";
  if (handover.components) return "own";
  const [first] = given;
  return (first === "set" || first === "min") && given.every((to) => to === first) ? first : "own";
}

export function withCapacities(stage: Stage, to: Exclude<Capacities, "own">): Stage {
  const { p_nom, s_nom, e_nom, components, ...others } = stage.handover ?? {};
  // What it is limited to is of no use without a rule.
  const rest = components && Object.keys(others).length > 0 ? { ...others, components } : others;
  return { ...stage, handover: to === "again" ? rest : { ...rest, p_nom: to, s_nom: to, e_nom: to } };
}

export const keepsDispatch = ({ handover = {} }: Stage) => handover.p === "set";

export function withDispatch(stage: Stage, isKept: boolean): Stage {
  const { p: _, ...others } = stage.handover ?? {};
  return { ...stage, handover: isKept ? { ...others, p: "set" } : others };
}

/** Whether all generators hold the voltage at their bus. */
export const holdsVoltage = ({ inputs = {} }: Stage) => inputs.Generator?.control === "PV";

export function withVoltage(stage: Stage, isHeld: boolean): Stage {
  const { control: _, ...others } = stage.inputs?.Generator ?? {};
  return { ...stage, inputs: { ...stage.inputs, Generator: isHeld ? { ...others, control: "PV" } : others } };
}

/** Another kind, with what it needs and without what it cannot have. */
export function withKind(stage: Stage, run: "optimize" | "power_flow", isFirst: boolean): Stage {
  const { overrides: _, options, ...rest } = stage;
  const { run: __, ...plain } = rest;
  if (run === "optimize") return withVoltage({ ...plain, options: options?.snapshots && { snapshots: options.snapshots } }, false);
  const next = withVoltage(withCapacities({ ...rest, run }, "again"), true);
  return isFirst ? next : withDispatch(next, true);
}

export interface Change {
  how: "scale" | "inputs";
  type: ComponentType;
  attribute: string;
  /** Null for all of the type. */
  names: string[] | null;
  value: Value;
}

/** The changes of a stage, each with all components that get the same value. */
export function changesOf(stage: Stage): Change[] {
  const found: Change[] = [];
  for (const how of ["scale", "inputs"] as const)
    for (const [type, entries] of Object.entries(stage[how] ?? {}) as [ComponentType, Patch[ComponentType]][])
      for (const [attribute, value] of Object.entries(entries!)) {
        if (how === "inputs" && type === "Generator" && attribute === "control" && value === "PV") continue;
        if (typeof value !== "object" || Array.isArray(value)) {
          found.push({ how, type, attribute, names: null, value });
          continue;
        }
        for (const same of Map.groupBy(Object.entries(value), ([, one]) => JSON.stringify(one)).values())
          found.push({ how, type, attribute, names: same.map(([name]) => name), value: same[0]![1] });
      }
  return found;
}

/** With one more change. The last one counts. `all` are the names of all components of its type. */
export function withChange(stage: Stage, { how, type, attribute, names, value }: Change, all: string[]): Stage {
  const before = stage[how]?.[type]?.[attribute];
  const isWhole = names === null || (names.length === all.length && all.every((name) => names.includes(name)));
  let next: Value | Record<string, Value> = value;
  if (!isWhole) {
    const isEach = typeof before === "object" && !Array.isArray(before);
    const known = before === undefined ? {} : isEach ? before : Object.fromEntries(all.map((name) => [name, before]));
    next = { ...known, ...Object.fromEntries(names.map((name) => [name, value])) };
  }
  return { ...stage, [how]: { ...stage[how], [type]: { ...stage[how]?.[type], [attribute]: next } } };
}

export function withoutChange(stage: Stage, { how, type, attribute, names }: Change): Stage {
  const { [attribute]: before, ...others } = stage[how]?.[type] ?? {};
  const left = names === null ? {} : Object.fromEntries(Object.entries(before as Record<string, Value>).filter(([name]) => !names.includes(name)));
  const entries = Object.keys(left).length > 0 ? { ...others, [attribute]: left } : others;
  return { ...stage, [how]: { ...stage[how], [type]: entries } };
}

/** The same with another name, also where others start from it. Null if that name is taken or empty. */
export function renamed(stages: Stage[], at: number, name: string): Stage[] | null {
  const old = stages[at]!.name;
  if (!name || stages.some((stage, i) => i !== at && stage.name === name)) return null;
  return stages.map((stage, i) => ({ ...stage, ...(i === at && { name }), ...(stage.after === old && { after: name }) }));
}

/** The stage that each one builds on, or null for the network. */
export const startsFrom = (stages: Stage[]) => stages.map(({ after }, i) => after ?? stages[i - 1]?.name ?? null);

/** Without one stage. Those that start from it start from the one that it started from. Only the first one starts from the network. */
export function without(stages: Stage[], at: number): Stage[] {
  const origins = startsFrom(stages);
  const gone = stages[at]!.name;
  const left = stages
    .map((stage, i) => ({ stage, from: origins[i] === gone ? origins[at]! : (origins[i] ?? null) }))
    .filter((_, i) => i !== at);
  return left.map(({ stage: { after: _, ...stage }, from }, i) => {
    const isBefore = from === (left[i - 1]?.stage.name ?? null);
    const next = isBefore || from === null ? stage : { ...stage, after: from };
    if (i > 0) return next;
    // The first one has nothing to receive.
    const { handover: __, ...first } = next;
    return first;
  });
}

/** The first name of this kind that is free, such as `stage 3`. */
export function freeName(stages: Stage[]): string {
  for (let i = stages.length + 1; ; i++) if (!stages.some(({ name }) => name === `stage ${i}`)) return `stage ${i}`;
}

/** The old and the new name, if exactly one stage has got another one. */
export function renamedIn(before: Stage[], after: Stage[]): [string, string] | null {
  if (before.length !== after.length) return null;
  const names = after.flatMap(({ name }, i): [string, string][] => (name === before[i]!.name ? [] : [[before[i]!.name, name]]));
  return names.length === 1 ? names[0]! : null;
}

/** A key for each stage that outlives a new name. It is unique, even if another stage takes the old name. */
export function keysOf(stages: Stage[], firstNames: Record<string, string>): string[] {
  const keys: string[] = [];
  for (const { name } of stages) {
    let key = firstNames[name] ?? name;
    while (keys.includes(key)) key += "'";
    keys.push(key);
  }
  return keys;
}

import { create } from "zustand";
import type { Actions } from "../../core/generated";

export interface Settings {
  solver: string;
  /** Empty texts leave the choice to the solver. */
  method: string;
  timeLimit: string;
  gap: string;
  threads: string;
  /** One option per line, such as `presolve = off`. */
  others: string;
}

export const DEFAULTS: Settings = {
  solver: "highs",
  method: "",
  timeLimit: "",
  gap: "",
  threads: "",
  others: "",
};

type Option = string | number | boolean;

function option(text: string): Option {
  if (text === "true" || text === "false") return text === "true";
  return text !== "" && Number.isFinite(Number(text)) ? Number(text) : text;
}

/** The options in the solver's own names. The fields for them exist for HiGHS only. */
export function toArguments(settings: Settings): Actions["optimize"]["arguments"] {
  const options: Record<string, Option> = {};
  if (settings.solver === "highs") {
    if (settings.method) options.solver = settings.method;
    if (settings.timeLimit) options.time_limit = Number(settings.timeLimit);
    if (settings.gap) options.mip_rel_gap = Number(settings.gap) / 100;
    if (settings.threads) options.threads = Number(settings.threads);
  }
  for (const line of settings.others.split("\n")) {
    const at = line.indexOf("=");
    // The server refuses a line without a value, and says so.
    const name = (at < 0 ? line : line.slice(0, at)).trim();
    if (name) options[name] = at < 0 ? "" : option(line.slice(at + 1).trim());
  }
  return { solver: settings.solver, options };
}

const METHODS: Option[] = ["simplex", "ipm", "pdlp"];

/** The other way round, for what the agent chooses. */
export function fromArguments(given: Actions["set_solver_settings"]["arguments"]): Settings {
  const settings = { ...DEFAULTS, solver: given.solver ?? DEFAULTS.solver };
  const others = { ...given.options };
  const take = (name: string) => {
    const value = others[name];
    delete others[name];
    return value === undefined ? "" : String(value);
  };
  if (settings.solver === "highs") {
    if (METHODS.includes(others.solver ?? "")) settings.method = take("solver");
    settings.timeLimit = take("time_limit");
    settings.threads = take("threads");
    const gap = take("mip_rel_gap");
    // Without the last digits, which come from the change of units.
    if (gap) settings.gap = String(Number((Number(gap) * 100).toPrecision(12)));
  }
  settings.others = Object.entries(others)
    .map(([name, value]) => `${name} = ${value}`)
    .join("\n");
  return settings;
}

const KEY = "gridduet-solver";

function load(): Settings {
  try {
    const kept = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    const known = Object.keys(DEFAULTS).filter((name) => typeof kept[name] === "string");
    return { ...DEFAULTS, ...Object.fromEntries(known.map((name) => [name, kept[name]])) };
  } catch {
    return DEFAULTS;
  }
}

/** How this browser solves. It is the same for all networks. */
export const useSolver = create<Settings>(load);

export function choose(change: Partial<Settings>) {
  useSolver.setState(change);
  localStorage.setItem(KEY, JSON.stringify(useSolver.getState()));
}

export const isChanged = (settings: Settings) =>
  JSON.stringify(settings) !== JSON.stringify(DEFAULTS);

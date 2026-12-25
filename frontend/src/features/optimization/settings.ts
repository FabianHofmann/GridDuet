import type { Actions } from "../../core/generated";

export interface Settings {
  solver: string;
  /** Empty texts leave the choice to the solver. */
  method: string;
  timeLimit: string;
  gap: string;
  threads: string;
  linearized: boolean;
  /** One option per line, such as `presolve = off`. */
  others: string;
}

export const DEFAULTS: Settings = {
  solver: "highs",
  method: "",
  timeLimit: "",
  gap: "",
  threads: "",
  linearized: false,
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
  return {
    solver: settings.solver,
    options,
    linearized_unit_commitment: settings.linearized,
  };
}

const METHODS: Option[] = ["simplex", "ipm", "pdlp"];

/** The other way round, for what the agent chooses. */
export function fromArguments(given: Actions["set_solver_settings"]["arguments"]): Settings {
  const settings = { ...DEFAULTS, solver: given.solver ?? DEFAULTS.solver };
  settings.linearized = given.linearized_unit_commitment ?? false;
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

const KEY = "pypsa-gui-solver";

export function load(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

export const store = (settings: Settings) => localStorage.setItem(KEY, JSON.stringify(settings));

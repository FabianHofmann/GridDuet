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

const KEY = "pypsa-gui-solver";

export function load(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

export const store = (settings: Settings) => localStorage.setItem(KEY, JSON.stringify(settings));

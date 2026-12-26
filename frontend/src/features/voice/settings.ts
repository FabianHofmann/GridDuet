import type { SetVoiceArgs } from "../../core/generated";

export interface Settings {
  read_aloud: boolean;
  voice: NonNullable<SetVoiceArgs["voice"]>;
  speed: number;
  interrupt: boolean;
}

const KEY = "pypsa-gui-voice";
const DEFAULTS: Settings = { read_aloud: true, voice: "F1", speed: 1, interrupt: true };

export const VOICES: Settings["voice"][] = ["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"];

export function load(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

export const store = (settings: Settings) => localStorage.setItem(KEY, JSON.stringify(settings));

/** What the agent leaves out stays as it is. */
export function change(settings: Settings, request: SetVoiceArgs): Settings {
  const { listening: _, download: __, ...rest } = request;
  const given = Object.entries(rest).filter(([, value]) => value !== null && value !== undefined);
  return { ...settings, ...Object.fromEntries(given) };
}

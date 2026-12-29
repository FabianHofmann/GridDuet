import type { SetVoiceArgs } from "../../core/generated";

export interface Settings {
  read_aloud: boolean;
  voice: NonNullable<SetVoiceArgs["voice"]>;
  speed: number;
  interrupt: boolean;
}

const KEY = "gridduet-voice";
/** The window of the desktop app on Linux does not take out what the loudspeaker says. The agent
 * would then answer itself again and again. */
const hearsItself = /Linux/.test(navigator.userAgent) && !/Chrome|Firefox/.test(navigator.userAgent);
const DEFAULTS: Settings = { read_aloud: true, voice: "F1", speed: 1, interrupt: !hearsItself };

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

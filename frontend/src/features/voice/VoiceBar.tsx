import { AudioLines, LoaderCircle, Mic, MicOff, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import type { VoiceUpdate } from "../../core/generated";
import { useRequest } from "../../core/opened";
import type { PanelProps } from "../../core/panels";
import { useTold } from "../../core/view";
import { change, load, store, VOICES, type Settings } from "./settings";
import { useVoice } from "./useVoice";
import "./voice.css";

/** Below the chat. While the microphone is on, it is visible beside other panels as well. */
export function VoiceBar({ visible }: PanelProps) {
  const [settings, setSettings] = useState(load);
  const [isOpen, setIsOpen] = useState(false);
  const { isOn, setIsOn, state, isListening, isSpeaking, download } = useVoice(settings);
  const update = (next: (old: Settings) => Settings) =>
    setSettings((old) => {
      store(next(old));
      return next(old);
    });
  useRequest("set_voice", (request) => {
    update((old) => change(old, request));
    // Only the window that the human looks at, if there are several.
    if (request.listening === false) setIsOn(false);
    else if (document.hidden) return;
    else if (request.download) download();
    else if (request.listening) setIsOn(true);
  });
  useTold("voice", { listening: isListening, status: state?.status, problem: state?.problem, ...settings });

  if (!visible && !isOn) return null;
  return (
    <section className="voice" aria-label="Voice">
      {isOn && !isListening && <Preparing state={state} download={download} />}
      <div className="voice-row">
        <button data-agent="set_voice.listening" className={isOn ? "primary" : ""} aria-pressed={isOn} onClick={() => setIsOn(!isOn)}>
          {isOn ? <MicOff /> : <Mic />} {isOn ? "Stop" : "Talk"}
        </button>
        {isListening && state && <Hearing state={state} isSpeaking={isSpeaking} />}
        <button
          data-agent="step"
          className="quiet icon"
          aria-label="Voice settings"
          title="Voice settings"
          aria-expanded={isOpen}
          onClick={() => setIsOpen(!isOpen)}
        >
          <SlidersHorizontal />
        </button>
      </div>
      {isListening && state?.held && <p className="muted">Next: {state.held}</p>}
      {isOpen && <VoiceSettings settings={settings} onChange={(next) => update(() => next)} />}
    </section>
  );
}

function Hearing({ state, isSpeaking }: { state: VoiceUpdate; isSpeaking: boolean }) {
  const text = state.hearing
    ? "Hearing you …"
    : state.recognizing
      ? "Understanding …"
      : isSpeaking
        ? "Speaking"
        : "Listening";
  return (
    <span className="voice-state" role="status" data-active={state.hearing || isSpeaking}>
      <AudioLines /> {text}
    </span>
  );
}

function Preparing({ state, download }: { state: VoiceUpdate | null; download: () => void }) {
  if (state?.status === "no_package")
    return (
      <p>
        Voice needs an extra package, which the desktop app does not have yet. Elsewhere, run{" "}
        <code>uv sync --extra voice</code> and start PyPSA GUI again.
      </p>
    );
  if (state?.status === "no_models" || state?.status === "failed")
    return (
      <>
        {state.problem && <p role="alert">{state.problem}</p>}
        <p>
          To talk, download the speech models once ({state.megabytes} MB). Your voice then stays on this
          computer. Only the text goes to the agent.
        </p>
        <button data-agent="set_voice.download" className="primary" onClick={download}>
          {state.status === "failed" ? "Try again" : "Download"}
        </button>
      </>
    );
  if (state?.status === "downloading")
    return (
      <label className="voice-progress">
        Downloading the speech models … {Math.round(state.progress * 100)} %
        <progress value={state.progress} />
      </label>
    );
  return (
    <p className="muted" role="status">
      <LoaderCircle className="voice-spin" />{" "}
      {state?.status === "ready" ? "Waiting for the microphone …" : "Loading the speech models …"}
    </p>
  );
}

function VoiceSettings({ settings, onChange }: { settings: Settings; onChange: (next: Settings) => void }) {
  const set = (next: Partial<Settings>) => onChange({ ...settings, ...next });
  return (
    <div className="voice-settings">
      <label>
        <input
          data-agent="set_voice.read_aloud"
          type="checkbox"
          checked={settings.read_aloud}
          onChange={(event) => set({ read_aloud: event.target.checked })}
        />{" "}
        Read answers aloud
      </label>
      <label title="Turn this off if the agent hears itself through your loudspeaker">
        <input
          data-agent="set_voice.interrupt"
          type="checkbox"
          checked={settings.interrupt}
          onChange={(event) => set({ interrupt: event.target.checked })}
        />{" "}
        Interrupt it by talking
      </label>
      <label>
        Voice{" "}
        <select
          data-agent="set_voice.voice"
          value={settings.voice}
          onChange={(event) => set({ voice: event.target.value as Settings["voice"] })}
        >
          {VOICES.map((voice) => (
            <option key={voice} value={voice}>
              {voice.startsWith("F") ? "Higher" : "Lower"} {voice.slice(1)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Speed{" "}
        <input
          data-agent="set_voice.speed"
          type="range"
          min={0.7}
          max={1.6}
          step={0.1}
          value={settings.speed}
          onChange={(event) => set({ speed: Number(event.target.value) })}
        />
      </label>
    </div>
  );
}

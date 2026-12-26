import { useEffect, useRef, useState } from "react";
import { openSocket } from "../../core/api";
import type { VoiceUpdate } from "../../core/generated";
import { showError } from "../../core/store";
import type { Settings } from "./settings";
import { Sound } from "./sound";

/** The server closes the connection with this when another window starts to talk. */
const TAKEN_OVER = 4001;

/** Talks with the server while `isOn`, and with the microphone once the models are ready. */
export function useVoice(settings: Settings) {
  const [isOn, setIsOn] = useState(false);
  const [state, setState] = useState<VoiceUpdate | null>(null);
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const socket = useRef<WebSocket>(null);
  const sound = useRef<Sound>(null);
  const wantsModels = useRef(false);
  const current = useRef(settings);
  current.current = settings;

  const tell = (message: object) => {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(message));
  };

  useEffect(() => {
    if (!isOn) return;
    let stopped = false;
    let rate = 0;
    let hushed = 0;
    const end = (problem?: string) => {
      if (stopped) return;
      if (problem) showError(problem);
      setIsOn(false);
    };
    const connection = openSocket("/ws/voice");
    connection.binaryType = "arraybuffer";
    socket.current = connection;
    connection.onopen = () => tell(current.current);
    connection.onclose = ({ code }) => end(code === TAKEN_OVER ? undefined : "The connection for the voice was lost.");
    connection.onmessage = ({ data }: MessageEvent<string | ArrayBuffer>) => {
      if (typeof data !== "string") {
        sound.current?.play(data, rate);
        return;
      }
      const update = JSON.parse(data) as VoiceUpdate;
      rate = update.sample_rate;
      if (update.hushed !== hushed) sound.current?.hush();
      hushed = update.hushed;
      const isMissing = update.status === "no_models" || update.status === "failed";
      if (isMissing && wantsModels.current) tell({ download: true });
      if (isMissing || update.status === "no_package") wantsModels.current = false;
      setState(update);
    };
    return () => {
      stopped = true;
      connection.close();
      socket.current = null;
      setState(null);
    };
  }, [isOn]);

  const isReady = state?.status === "ready";
  useEffect(() => {
    if (!isReady) return;
    let stopped = false;
    let opened: Sound | null = null;
    const fail = (problem: unknown) => {
      if (stopped) return;
      showError(problem);
      setIsOn(false);
    };
    const hear = (samples: ArrayBuffer) => {
      if (socket.current?.readyState !== WebSocket.OPEN) return;
      // Silence instead of nothing, so that what was said before comes to its end.
      const isDeaf = !current.current.interrupt && opened?.isPlaying;
      socket.current.send(isDeaf ? new ArrayBuffer(samples.byteLength) : samples);
    };
    Sound.open({ hear, onPlaying: setIsSpeaking, onEnd: fail })
      .then((next) => {
        if (stopped) return next.close();
        opened = sound.current = next;
        setIsListening(true);
      })
      .catch(fail);
    return () => {
      stopped = true;
      opened?.close();
      sound.current = null;
      setIsListening(false);
      setIsSpeaking(false);
    };
  }, [isReady]);

  useEffect(() => {
    tell(settings);
    if (!settings.read_aloud) sound.current?.hush();
  }, [settings]);

  /** Also turns the voice on, if it is not yet. */
  const download = () => {
    if (state) return tell({ download: true });
    wantsModels.current = true;
    setIsOn(true);
  };
  return { isOn, setIsOn, state, isListening, isSpeaking, download };
}

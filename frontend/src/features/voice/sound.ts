import capture from "./capture.js?url&no-inline";

/** The rate that the server expects, see capture.js. */
const HIGHEST_TONE = 7000;
/** What the loudspeaker still says after the sound has ended here. */
const ECHO_SECONDS = 0.3;

/** The microphone and the loudspeaker. */
export class Sound {
  private playing = new Set<AudioBufferSourceNode>();
  private playedUntil = 0;

  private constructor(
    private context: AudioContext,
    private stream: MediaStream,
    private onPlaying: (isPlaying: boolean) => void,
  ) {}

  static async open(options: {
    hear: (samples: ArrayBuffer) => void;
    onPlaying: (isPlaying: boolean) => void;
    onEnd: (problem: string) => void;
  }): Promise<Sound> {
    if (!navigator.mediaDevices?.getUserMedia)
      throw new Error("This window cannot use the microphone. Open PyPSA GUI in a browser instead.");
    const stream = await navigator.mediaDevices
      .getUserMedia({
        // The browser takes out what the loudspeaker says, so that the agent does not hear itself.
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      })
      .catch((error: unknown) => {
        const name = error instanceof DOMException ? error.name : "";
        if (name === "NotAllowedError")
          throw new Error("The browser does not allow the microphone for this page. Allow it beside the address, then try again.");
        if (name === "NotFoundError") throw new Error("There is no microphone.");
        throw error;
      });
    const context = new AudioContext();
    try {
      await context.audioWorklet.addModule(capture);
      // A browser may hold back sound until someone clicks. This does not wait for it.
      void context.resume();
      const lowpass = () => new BiquadFilterNode(context, { type: "lowpass", frequency: HIGHEST_TONE });
      const worklet = new AudioWorkletNode(context, "capture", { channelCount: 1, channelCountMode: "explicit" });
      worklet.port.onmessage = ({ data }: MessageEvent<ArrayBuffer>) => options.hear(data);
      new MediaStreamAudioSourceNode(context, { mediaStream: stream })
        .connect(lowpass())
        .connect(lowpass())
        .connect(worklet)
        // It is silent, but without a way out it would not run everywhere.
        .connect(context.destination);
    } catch (error) {
      stream.getTracks().forEach((track) => track.stop());
      void context.close();
      throw error;
    }
    stream.getAudioTracks()[0]!.onended = () => options.onEnd("The microphone was disconnected.");
    return new Sound(context, stream, options.onPlaying);
  }

  /** Whether the loudspeaker can be heard. */
  get isPlaying() {
    return this.playing.size > 0 || this.context.currentTime < this.playedUntil + ECHO_SECONDS;
  }

  /** Play this after what is playing already. */
  play(samples: ArrayBuffer, rate: number) {
    const whole = Float32Array.from(new Int16Array(samples), (value) => value / 32768);
    if (whole.length === 0) return;
    const buffer = this.context.createBuffer(1, whole.length, rate);
    buffer.copyToChannel(whole, 0);
    const node = new AudioBufferSourceNode(this.context, { buffer });
    node.connect(this.context.destination);
    node.onended = () => {
      if (this.playing.delete(node) && this.playing.size === 0) this.onPlaying(false);
    };
    const start = Math.max(this.context.currentTime, this.playedUntil);
    node.start(start);
    this.playedUntil = start + buffer.duration;
    this.playing.add(node);
    this.onPlaying(true);
  }

  hush() {
    if (this.playing.size === 0) return;
    const nodes = [...this.playing];
    this.playing.clear();
    nodes.forEach((node) => node.stop());
    this.playedUntil = this.context.currentTime;
    this.onPlaying(false);
  }

  close() {
    this.hush();
    this.stream.getTracks().forEach((track) => track.stop());
    void this.context.close();
  }
}

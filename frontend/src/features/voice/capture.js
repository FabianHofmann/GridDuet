/**
 * Runs beside the page and hands on what the microphone hears, as 16-bit samples at the
 * rate that the speech models expect. The sound has no higher tones than that rate allows.
 */
const RATE = 16000;
const PART = 1600;

registerProcessor(
  "capture",
  class extends AudioWorkletProcessor {
    part = new Int16Array(PART);
    filled = 0;
    /** Where the next sample is, counted from the start of the next block. */
    next = 0;
    last = 0;

    process([input]) {
      const sound = input[0];
      if (!sound) return true;
      const step = sampleRate / RATE;
      while (this.next <= sound.length - 1) {
        const before = Math.floor(this.next);
        const share = this.next - before;
        const start = before < 0 ? this.last : sound[before];
        const value = start + (sound[before + 1] ?? start) * share - start * share;
        this.part[this.filled++] = Math.max(-1, Math.min(1, value)) * 32767;
        if (this.filled === PART) {
          this.port.postMessage(this.part.buffer, [this.part.buffer]);
          this.part = new Int16Array(PART);
          this.filled = 0;
        }
        this.next += step;
      }
      this.next -= sound.length;
      this.last = sound[sound.length - 1];
      return true;
    }
  },
);

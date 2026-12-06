/**
 * 24 kHz 16-bit PCM playback scheduler with <150 ms barge-in queue flushing
 * plus Web Speech API spoken voice fallback for local Hinglish/Marwari responses.
 */

export interface PcmPlayerCallbacks {
  onPlaybackStateChange?: (isSpeaking: boolean, rms: number) => void;
}

export class PcmPlayer {
  private context: AudioContext | null = null;
  private activeSources: Set<AudioBufferSourceNode> = new Set();
  private nextStartTime = 0;
  private readonly sampleRate = 24000;
  private callbacks: PcmPlayerCallbacks;

  constructor(callbacks: PcmPlayerCallbacks = {}) {
    this.callbacks = callbacks;
  }

  private ensureContext(): AudioContext {
    if (!this.context) {
      const AudioCtx = window.AudioContext;
      this.context = new AudioCtx({ sampleRate: this.sampleRate });
    }
    if (this.context.state === "suspended") {
      void this.context.resume();
    }
    return this.context;
  }

  /** Warm up WebAudio playback on user gesture so incoming voice audio plays immediately. */
  warmUp(): void {
    try {
      this.ensureContext();
    } catch {
      // Ignore if AudioContext is unavailable in headless/test environments.
    }
  }

  /** Decode 24 kHz 16-bit signed LE PCM bytes and schedule seamlessly on playback timeline. */
  enqueuePcm(pcmBuffer: ArrayBuffer): void {
    if (pcmBuffer.byteLength < 2) {
      return;
    }
    const ctx = this.ensureContext();
    const sampleCount = Math.floor(pcmBuffer.byteLength / 2);
    const view = new DataView(pcmBuffer);
    const floatSamples = new Float32Array(sampleCount);

    let sumSq = 0;
    for (let i = 0; i < sampleCount; i += 1) {
      const sample = view.getInt16(i * 2, true) / 0x8000;
      floatSamples[i] = sample;
      sumSq += sample * sample;
    }
    const rms = Math.min(1, Math.sqrt(sumSq / sampleCount) * 3.0);

    const audioBuffer = ctx.createBuffer(1, sampleCount, this.sampleRate);
    audioBuffer.copyToChannel(floatSamples, 0);

    const source = ctx.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(ctx.destination);

    const startAt = Math.max(ctx.currentTime + 0.005, this.nextStartTime);
    this.nextStartTime = startAt + audioBuffer.duration;
    this.activeSources.add(source);
    this.callbacks.onPlaybackStateChange?.(true, rms);

    source.onended = () => {
      this.activeSources.delete(source);
      if (this.activeSources.size === 0) {
        this.callbacks.onPlaybackStateChange?.(false, 0);
      }
    };
    source.start(startAt);
  }

  /** Speak Hinglish/Marwari reply via browser SpeechSynthesis when native PCM voice is absent. */
  speakText(text: string): void {
    const cleaned = text.trim();
    if (!cleaned || typeof window === "undefined" || !("speechSynthesis" in window)) {
      return;
    }
    try {
      const synth = window.speechSynthesis;
      synth.cancel();
      const utterance = new SpeechSynthesisUtterance(cleaned);
      const voices = synth.getVoices();
      const preferred =
        voices.find((v) => v.lang.toLowerCase() === "hi-in") ??
        voices.find((v) => v.lang.toLowerCase() === "en-in") ??
        voices.find((v) => v.lang.toLowerCase().startsWith("en"));
      if (preferred) {
        utterance.voice = preferred;
        utterance.lang = preferred.lang;
      } else {
        utterance.lang = "en-IN";
      }
      utterance.rate = 1.02;
      utterance.pitch = 1.0;
      utterance.onstart = () => {
        this.callbacks.onPlaybackStateChange?.(true, 0.42);
      };
      utterance.onend = () => {
        if (this.activeSources.size === 0) {
          this.callbacks.onPlaybackStateChange?.(false, 0);
        }
      };
      utterance.onerror = () => {
        if (this.activeSources.size === 0) {
          this.callbacks.onPlaybackStateChange?.(false, 0);
        }
      };
      synth.speak(utterance);
    } catch {
      // Ignore speech synthesis errors cleanly.
    }
  }

  /** Immediately halt all scheduled audio buffers and speech synthesis on barge-in (<150 ms cutoff). */
  flush(): void {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore speechSynthesis cancel failure cleanly.
      }
    }
    for (const source of this.activeSources) {
      try {
        source.onended = null;
        source.stop(0);
        source.disconnect();
      } catch {
        // Ignore already-stopped nodes.
      }
    }
    this.activeSources.clear();
    if (this.context) {
      this.nextStartTime = this.context.currentTime;
    } else {
      this.nextStartTime = 0;
    }
    this.callbacks.onPlaybackStateChange?.(false, 0);
  }

  async close(): Promise<void> {
    this.flush();
    if (this.context) {
      await this.context.close();
      this.context = null;
    }
  }
}

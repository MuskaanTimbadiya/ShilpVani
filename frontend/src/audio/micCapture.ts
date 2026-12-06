import type { AcousticTelemetry } from "../types/contracts";

/** Microphone capture pipeline producing 16 kHz PCM chunks via AudioWorklet with 85 dB HPF. */

export class MicPermissionDeniedError extends Error {
  constructor(message = "Microphone permission was denied by the browser.") {
    super(message);
    this.name = "MicPermissionDeniedError";
  }
}

export interface MicCaptureCallbacks {
  onAudioChunk: (pcmBuffer: ArrayBuffer) => void;
  onRms: (rms: number) => void;
  onAcousticTelemetry?: (telemetry: AcousticTelemetry) => void;
}

export class MicCapture {
  private stream: MediaStream | null = null;
  private context: AudioContext | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private workletNode: AudioWorkletNode | null = null;

  async start(callbacks: MicCaptureCallbacks): Promise<void> {
    if (this.context) {
      return;
    }

    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Browser microphone capture (getUserMedia) is unavailable.");
    }

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (err: unknown) {
      const domName = err instanceof DOMException ? err.name : "";
      if (domName === "NotAllowedError" || domName === "PermissionDeniedError") {
        throw new MicPermissionDeniedError();
      }
      throw err;
    }

    const AudioCtx = window.AudioContext;
    const context = new AudioCtx();
    this.context = context;

    if (context.state === "suspended") {
      await context.resume();
    }

    await context.audioWorklet.addModule("/audio-worklet-processor.js");

    this.sourceNode = context.createMediaStreamSource(this.stream);
    this.workletNode = new AudioWorkletNode(context, "shilpvani-pcm-capture");
    this.workletNode.port.onmessage = (
      event: MessageEvent<{ pcm?: ArrayBuffer; rms?: number; telemetry?: AcousticTelemetry }>
    ) => {
      if (event.data.pcm) {
        callbacks.onAudioChunk(event.data.pcm);
      }
      if (typeof event.data.rms === "number") {
        callbacks.onRms(event.data.rms);
      }
      if (event.data.telemetry && callbacks.onAcousticTelemetry) {
        callbacks.onAcousticTelemetry(event.data.telemetry);
      }
    };

    // Route through a silent GainNode so AudioWorklet stays active without echoing mic locally.
    const zeroGain = context.createGain();
    zeroGain.gain.value = 0;
    this.sourceNode.connect(this.workletNode);
    this.workletNode.connect(zeroGain);
    zeroGain.connect(context.destination);
  }

  async stop(): Promise<void> {
    if (this.workletNode) {
      this.workletNode.port.onmessage = null;
      this.workletNode.disconnect();
      this.workletNode = null;
    }
    if (this.sourceNode) {
      this.sourceNode.disconnect();
      this.sourceNode = null;
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        track.stop();
      }
      this.stream = null;
    }
    if (this.context) {
      await this.context.close();
      this.context = null;
    }
  }
}

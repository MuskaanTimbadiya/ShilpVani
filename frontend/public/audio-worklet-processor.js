/**
 * ShilpVani 16 kHz 16-bit PCM AudioWorkletProcessor.
 * Downsamples browser capture rate (typically 48kHz/44.1kHz) to 16,000 Hz mono PCM
 * and posts ~20ms (320-sample) chunks alongside real-time RMS amplitude.
 */
class ShilpVaniPcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._targetRate = 16000;
    this._chunkSamples = 320;
    this._buffer = new Int16Array(this._chunkSamples);
    this._writeIndex = 0;
    this._fractionalPos = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0 || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    const ratio = sampleRate / this._targetRate;

    let sumSq = 0;
    for (let i = 0; i < channel.length; i += 1) {
      sumSq += channel[i] * channel[i];
    }
    const rms = Math.min(1, Math.sqrt(sumSq / channel.length) * 3.5);

    while (this._fractionalPos < channel.length) {
      const idx = Math.floor(this._fractionalPos);
      const nextIdx = Math.min(idx + 1, channel.length - 1);
      const frac = this._fractionalPos - idx;
      const sample = channel[idx] + (channel[nextIdx] - channel[idx]) * frac;
      const clamped = Math.max(-1, Math.min(1, sample));
      this._buffer[this._writeIndex] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
      this._writeIndex += 1;

      if (this._writeIndex >= this._chunkSamples) {
        const out = this._buffer.slice(0);
        this.port.postMessage({ pcm: out.buffer, rms }, [out.buffer]);
        this._writeIndex = 0;
      }

      this._fractionalPos += ratio;
    }

    this._fractionalPos -= channel.length;
    return true;
  }
}

registerProcessor("shilpvani-pcm-capture", ShilpVaniPcmCaptureProcessor);

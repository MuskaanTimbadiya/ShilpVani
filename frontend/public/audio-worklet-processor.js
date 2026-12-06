/**
 * ShilpVani 16 kHz 16-bit PCM AudioWorkletProcessor with 85 dB Grinder Rumble High-Pass Filter.
 * Applies a 1st-order 180 Hz high-pass filter before downsampling to 16,000 Hz mono PCM
 * and posts ~20ms (320-sample) chunks alongside real-time RMS, noise floor, and SNR telemetry.
 */
class ShilpVaniPcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._targetRate = 16000;
    this._chunkSamples = 320;
    this._buffer = new Int16Array(this._chunkSamples);
    this._writeIndex = 0;
    this._fractionalPos = 0;

    // 1st-order 180 Hz high-pass state to attenuate stone-grinder low-end motor rumble
    this._hpPrevX = 0;
    this._hpPrevY = 0;
    this._noiseFloorRms = 0.008;
    this._telemetryCount = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0 || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    const ratio = sampleRate / this._targetRate;
    const rc = 1 / (2 * Math.PI * 180);
    const dt = 1 / sampleRate;
    const alpha = rc / (rc + dt);

    const filtered = new Float32Array(channel.length);
    let rawSq = 0;
    let filtSq = 0;
    for (let i = 0; i < channel.length; i += 1) {
      const x = channel[i];
      rawSq += x * x;
      const y = alpha * (this._hpPrevY + x - this._hpPrevX);
      this._hpPrevX = x;
      this._hpPrevY = y;
      filtered[i] = y;
      filtSq += y * y;
    }

    const rawRms = Math.max(1e-6, Math.sqrt(rawSq / channel.length));
    const filtRms = Math.max(1e-6, Math.sqrt(filtSq / channel.length));
    const rms = Math.min(1, filtRms * 3.5);

    // Track stationary workshop noise floor cleanly (fast decay, slow rise)
    if (filtRms < this._noiseFloorRms) {
      this._noiseFloorRms = this._noiseFloorRms * 0.92 + filtRms * 0.08;
    } else {
      this._noiseFloorRms = this._noiseFloorRms * 0.996 + filtRms * 0.004;
    }
    const snrDb = Math.max(0, 20 * Math.log10(filtRms / Math.max(1e-6, this._noiseFloorRms)));
    const suppressionDb = Math.max(0, 20 * Math.log10(rawRms / filtRms));
    const noiseFloorDbfs = Math.max(-96, 20 * Math.log10(Math.max(1e-5, this._noiseFloorRms)));

    while (this._fractionalPos < filtered.length) {
      const idx = Math.floor(this._fractionalPos);
      const nextIdx = Math.min(idx + 1, filtered.length - 1);
      const frac = this._fractionalPos - idx;
      const sample = filtered[idx] + (filtered[nextIdx] - filtered[idx]) * frac;
      const clamped = Math.max(-1, Math.min(1, sample));
      this._buffer[this._writeIndex] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
      this._writeIndex += 1;

      if (this._writeIndex >= this._chunkSamples) {
        const out = this._buffer.slice(0);
        this._telemetryCount += 1;
        const msg = { pcm: out.buffer, rms };
        if (this._telemetryCount % 5 === 0) {
          msg.telemetry = {
            snrDb: Math.round(snrDb * 10) / 10,
            noiseFloorDbfs: Math.round(noiseFloorDbfs * 10) / 10,
            suppressionDb: Math.round(suppressionDb * 10) / 10,
            speechActive: snrDb >= 2.5 && filtRms > 0.015,
          };
        }
        this.port.postMessage(msg, [out.buffer]);
        this._writeIndex = 0;
      }

      this._fractionalPos += ratio;
    }

    this._fractionalPos -= filtered.length;
    return true;
  }
}

registerProcessor("shilpvani-pcm-capture", ShilpVaniPcmCaptureProcessor);

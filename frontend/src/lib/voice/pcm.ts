/** What the server accepts (docs/voice-protocol.md): 16 kHz mono, 16-bit, in 20 ms frames. */
export const INPUT_RATE = 16000;
export const FRAME_SAMPLES = 320;

const PHASES = 64;

/**
 * Streaming sample-rate conversion to INPUT_RATE. Browsers record at 44.1 or 48 kHz; dropping samples
 * would fold high frequencies back into the speech, so each output sample is a low-pass-filtered
 * (windowed sinc) read of the input.
 */
export function createResampler(inputRate: number, outputRate = INPUT_RATE): (input: Float32Array) => Float32Array {
  if (inputRate === outputRate) return (input) => input;
  const step = inputRate / outputRate;
  const half = Math.ceil(12 * Math.max(1, step));
  const cutoff = 0.45 / Math.max(1, step);           // cycles per input sample

  const kernels = Array.from({ length: PHASES + 1 }, (_, p) => {
    const kernel = new Float32Array(2 * half);
    let sum = 0;
    for (let k = 0; k < kernel.length; k++) {
      const t = k - half + 1 - p / PHASES;
      const x = 2 * Math.PI * cutoff * t;
      const sinc = x === 0 ? 1 : Math.sin(x) / x;
      kernel[k] = sinc * (0.5 + 0.5 * Math.cos((Math.PI * t) / half));
      sum += kernel[k];
    }
    return kernel.map((v) => v / sum);
  });

  let buffer = new Float32Array(half);               // the input still needed, starting with silence
  let position = half;                               // where the next output sample falls in it
  return (input) => {
    const joined = new Float32Array(buffer.length + input.length);
    joined.set(buffer);
    joined.set(input, buffer.length);
    const out: number[] = [];
    while (Math.floor(position) + half < joined.length) {
      const whole = Math.floor(position);
      const kernel = kernels[Math.round((position - whole) * PHASES)];
      let value = 0;
      for (let k = 0; k < kernel.length; k++) value += joined[whole - half + 1 + k] * kernel[k];
      out.push(value);
      position += step;
    }
    const drop = Math.min(joined.length, Math.floor(position) - half + 1);
    buffer = joined.slice(drop);
    position -= drop;
    return Float32Array.from(out);
  };
}

/** Collects samples into exact 20 ms frames of 16-bit PCM. (Int16Array is little-endian on every browser platform.) */
export function createFramer(onFrame: (frame: ArrayBuffer) => void): (samples: Float32Array) => void {
  let frame = new Int16Array(FRAME_SAMPLES);
  let filled = 0;
  return (samples) => {
    for (const s of samples) {
      frame[filled++] = Math.round(Math.max(-1, Math.min(1, s)) * 32767);
      if (filled === FRAME_SAMPLES) {
        onFrame(frame.buffer);
        frame = new Int16Array(FRAME_SAMPLES);
        filled = 0;
      }
    }
  };
}

export function pcmToFloat(pcm: ArrayBuffer): Float32Array<ArrayBuffer> {
  const samples = new Int16Array(pcm);
  const out = new Float32Array(samples.length);
  for (let i = 0; i < samples.length; i++) out[i] = samples[i] / 32768;
  return out;
}

/** Loudness 0..1 for the level meter; quiet speech is already clearly visible. */
export function level(samples: Float32Array): number {
  let sum = 0;
  for (const s of samples) sum += s * s;
  return Math.min(1, Math.sqrt(sum / (samples.length || 1)) * 6);
}

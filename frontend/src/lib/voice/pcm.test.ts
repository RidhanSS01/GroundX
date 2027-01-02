import { describe, expect, it } from "vitest";
import { createFramer, createResampler, FRAME_SAMPLES, level, pcmToFloat } from "./pcm";

const sine = (hz: number, rate: number, seconds: number) =>
  Float32Array.from({ length: Math.round(rate * seconds) }, (_, i) => 0.5 * Math.sin((2 * Math.PI * hz * i) / rate));
const rms = (x: Float32Array) => Math.sqrt(x.reduce((sum, v) => sum + v * v, 0) / x.length);

/** Feeds the input in microphone-sized blocks, as the worklet does. */
function resampleInBlocks(input: Float32Array, rate: number): Float32Array {
  const resample = createResampler(rate);
  const block = Math.round(rate / 50);
  const out: number[] = [];
  for (let i = 0; i < input.length; i += block) out.push(...resample(input.slice(i, i + block)));
  return Float32Array.from(out);
}

describe("createResampler", () => {
  it.each([48000, 44100, 24000, 8000])("turns one second at %i Hz into one second at 16 kHz", (rate) => {
    expect(Math.abs(resampleInBlocks(sine(440, rate, 1), rate).length - 16000)).toBeLessThanOrEqual(30);
  });

  it.each([48000, 44100])("keeps a speech-range tone intact across blocks (%i Hz)", (rate) => {
    const out = resampleInBlocks(sine(1000, rate, 1), rate).slice(200);
    // The same tone at 16 kHz, whatever its phase: what is left after removing it is the distortion.
    let a = 0, b = 0;
    out.forEach((v, i) => { a += v * Math.sin((2 * Math.PI * i) / 16); b += v * Math.cos((2 * Math.PI * i) / 16); });
    a *= 2 / out.length; b *= 2 / out.length;
    const residual = out.map((v, i) => v - a * Math.sin((2 * Math.PI * i) / 16) - b * Math.cos((2 * Math.PI * i) / 16));
    expect(Math.hypot(a, b)).toBeCloseTo(0.5, 1);
    expect(rms(residual) / rms(out)).toBeLessThan(0.02);
  });

  it("removes tones the lower rate cannot hold instead of folding them into speech", () => {
    expect(rms(resampleInBlocks(sine(12000, 48000, 1), 48000).slice(200))).toBeLessThan(0.005);
  });

  it("passes 16 kHz through untouched", () => {
    const input = sine(440, 16000, 0.1);
    expect(createResampler(16000)(input)).toBe(input);
  });
});

describe("createFramer", () => {
  it("cuts any block size into exact 640-byte frames and loses nothing", () => {
    const frames: ArrayBuffer[] = [];
    const push = createFramer((f) => frames.push(f));
    const input = Float32Array.from({ length: FRAME_SAMPLES * 3 + 50 }, (_, i) => i / 2000);
    for (let i = 0; i < input.length; i += 77) push(input.slice(i, i + 77));
    expect(frames.map((f) => f.byteLength)).toEqual([640, 640, 640]);
    const samples = frames.flatMap((f) => [...pcmToFloat(f)]);
    samples.forEach((v, i) => expect(v).toBeCloseTo(input[i], 3));
  });

  it("clips instead of wrapping around", () => {
    let frame: ArrayBuffer | null = null;
    createFramer((f) => { frame = f; })(new Float32Array(FRAME_SAMPLES).fill(3));
    expect(new Int16Array(frame!)[0]).toBe(32767);
  });
});

it("level is 0 for silence, and never above 1", () => {
  expect(level(new Float32Array(320))).toBe(0);
  expect(level(new Float32Array(0))).toBe(0);
  expect(level(new Float32Array(320).fill(1))).toBe(1);
});

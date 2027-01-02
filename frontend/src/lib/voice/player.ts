import { pcmToFloat } from "./pcm";

export interface Player {
  readonly playing: boolean;
  play: (pcm: ArrayBuffer, sampleRate: number) => void;
  /** Silence now: everything queued is dropped. */
  stop: () => void;
}

/** Started this far ahead after a gap, so a slightly late next chunk does not crackle. */
const LEAD_S = 0.08;

/** Plays PCM chunks back to back. `onDrained` fires whenever the queue runs empty by itself. */
export function createPlayer(context: AudioContext, onDrained: () => void): Player {
  const queued = new Set<AudioBufferSourceNode>();
  let nextStart = 0;
  return {
    get playing() {
      return queued.size > 0;
    },
    play(pcm, sampleRate) {
      const samples = pcmToFloat(pcm);
      if (samples.length === 0) return;
      const buffer = context.createBuffer(1, samples.length, sampleRate);
      buffer.copyToChannel(samples, 0);
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      source.onended = () => {
        queued.delete(source);
        if (queued.size === 0) onDrained();
      };
      if (nextStart < context.currentTime) nextStart = context.currentTime + LEAD_S;
      source.start(nextStart);
      nextStart += buffer.duration;
      queued.add(source);
    },
    stop() {
      for (const source of queued) {
        source.onended = null;
        source.stop();
      }
      queued.clear();
      nextStart = 0;
    },
  };
}

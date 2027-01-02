import { createFramer, createResampler, level } from "./pcm";

export interface Microphone {
  setMuted: (muted: boolean) => void;
  stop: () => void;
}

export interface MicrophoneHandlers {
  onFrame: (frame: ArrayBuffer) => void;
  onLevel: (level: number) => void;
  /** The device went away (unplugged, or permission taken back). */
  onLost: () => void;
}

/** Asks for the microphone and streams it as protocol frames. Rejects with the browser's DOMException. */
export async function openMicrophone(context: AudioContext, handlers: MicrophoneHandlers): Promise<Microphone> {
  // Browsers hide the microphone from pages that are neither https nor localhost.
  if (!navigator.mediaDevices) throw new DOMException("microphone needs a secure page", "SecurityError");
  const stream = await navigator.mediaDevices.getUserMedia({
    // Echo cancellation keeps the spoken answer, coming out of the speakers, from interrupting itself.
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  const [track] = stream.getAudioTracks();
  try {
    await context.audioWorklet.addModule("/voice-capture.worklet.js");
  } catch (err) {
    track.stop();
    throw err;
  }
  const source = context.createMediaStreamSource(stream);
  const capture = new AudioWorkletNode(context, "voice-capture", { channelCount: 1, channelCountMode: "explicit" });
  const resample = createResampler(context.sampleRate);
  const frame = createFramer(handlers.onFrame);
  capture.port.onmessage = (e: MessageEvent<Float32Array>) => {
    handlers.onLevel(level(e.data));
    frame(resample(e.data));
  };
  track.onended = handlers.onLost;
  source.connect(capture);
  capture.connect(context.destination);              // it outputs silence; unconnected nodes are not run

  return {
    // A disabled track delivers silence, so the session stays open and the server hears nothing.
    setMuted: (muted) => { track.enabled = !muted; },
    stop: () => {
      track.onended = null;
      capture.port.onmessage = null;
      source.disconnect();
      capture.disconnect();
      track.stop();
    },
  };
}

import { openMicrophone, type Microphone, type MicrophoneHandlers } from "./microphone";
import { createPlayer, type Player } from "./player";
import { INPUT_RATE } from "./pcm";
import { describeMicrophoneError, describeVoiceError, endsAnswer, type VoiceErrorEvent, type VoiceEvent } from "./protocol";

export type VoicePhase = "connecting" | "listening" | "hearing" | "transcribing" | "thinking" | "speaking";

export interface VoiceOptions {
  url: string;
  conversationId: string | null;
  domains: string[];
  isGuest: boolean;
  /** Runs before connecting: the socket can only send the cookies the browser already has. */
  prepare: () => Promise<unknown>;
  onPhase: (phase: VoicePhase) => void;
  onEvent: (event: VoiceEvent) => void;
  onLevel: (level: number) => void;
  /** The sentence being spoken ("" when nothing is). */
  onCaption: (text: string) => void;
  /** A problem the session survives. */
  onNotice: (message: string) => void;
  /** The session is over and everything is released. `message` says why, unless the person ended it. */
  onEnd: (message: string | null) => void;
}

/** The browser pieces, replaceable in tests. */
export interface VoiceDevices {
  createContext: () => AudioContext;
  openMicrophone: (context: AudioContext, handlers: MicrophoneHandlers) => Promise<Microphone>;
  createPlayer: (context: AudioContext, onDrained: () => void) => Player;
  createSocket: (url: string) => WebSocket;
}

const BROWSER: VoiceDevices = {
  createContext: () => new AudioContext(),
  openMicrophone,
  createPlayer,
  createSocket: (url) => new WebSocket(url),
};

/**
 * One voice conversation: microphone -> WebSocket -> speakers (docs/voice-protocol.md). The server
 * decides when a question ends and when talking over an answer interrupts it; this class plays,
 * silences and reports. Create it inside a click handler: browsers only allow sound after a gesture.
 */
export class VoiceSession {
  private context: AudioContext;
  private player: Player;
  private microphone: Microphone | null = null;
  private socket: WebSocket | null = null;
  private phase: VoicePhase = "connecting";
  private ready = false;
  private ended = false;
  private muted = false;
  private hearing = false;
  /** The server is working on an answer (from the transcript to done, interrupted or an error). */
  private answering = false;
  /** Interrupt was pressed: audio still on its way for that answer must not be played. */
  private dropAudio = false;
  private sampleRate = 24000;
  private lastError: VoiceErrorEvent | null = null;

  constructor(private options: VoiceOptions, private devices: VoiceDevices = BROWSER) {
    this.context = devices.createContext();
    this.player = devices.createPlayer(this.context, () => this.onDrained());
    void this.connect();
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    this.microphone?.setMuted(muted);
  }

  /** Stop the answer being written or spoken. */
  interrupt(): void {
    this.player.stop();
    this.options.onCaption("");
    if (this.answering) {
      this.dropAudio = true;
      this.send({ type: "interrupt" });
    } else if (this.phase === "speaking") {
      this.setPhase("listening");                    // the server had finished; only the last words were left
    }
  }

  /** "I have finished speaking", for rooms too noisy for the server to notice. */
  finishSpeaking(): void {
    this.send({ type: "end_utterance" });
  }

  end(message: string | null = null): void {
    if (this.ended) return;
    this.ended = true;
    this.send({ type: "stop" });
    this.socket?.close();
    this.microphone?.stop();
    this.player.stop();
    void this.context.close();
    this.options.onEnd(message);
  }

  // ---------------------------------------------------------------- connecting
  private async connect(): Promise<void> {
    // The microphone comes first: while the permission question is open, no server session is running.
    let microphone: Microphone;
    try {
      void this.context.resume();
      microphone = await this.devices.openMicrophone(this.context, {
        onFrame: (frame) => { if (this.ready && this.socket?.readyState === 1) this.socket.send(frame); },
        onLevel: (level) => this.options.onLevel(this.muted ? 0 : level),
        onLost: () => this.end("The microphone was disconnected."),
      });
    } catch (err) {
      this.end(describeMicrophoneError(err));
      return;
    }
    if (this.ended) return microphone.stop();
    this.microphone = microphone;
    microphone.setMuted(this.muted);
    try {
      await this.options.prepare();
    } catch {
      // Offline: the socket below fails too and reports it.
    }
    if (this.ended) return;

    const socket = this.devices.createSocket(this.options.url);
    this.socket = socket;
    socket.binaryType = "arraybuffer";
    socket.onopen = () => this.send({
      type: "start", sample_rate: INPUT_RATE, format: "pcm_s16le", channels: 1,
      ...(this.options.conversationId ? { conversation_id: this.options.conversationId } : {}),
      ...(this.options.domains.length ? { domains: this.options.domains } : {}),
    });
    socket.onmessage = (e: MessageEvent<string | ArrayBuffer>) => {
      if (this.ended) return;
      if (typeof e.data === "string") this.onServerEvent(JSON.parse(e.data) as VoiceEvent);
      else this.onAudio(e.data);
    };
    socket.onclose = () => this.end(
      this.lastError ? describeVoiceError(this.lastError, this.options.isGuest)
        : this.ready ? "The voice connection was lost. Start voice mode again to go on."
          : "Could not connect to voice. Check your connection and try again.",
    );
  }

  private send(message: object): void {
    if (this.socket?.readyState === 1) this.socket.send(JSON.stringify(message));
  }

  // ---------------------------------------------------------------- server -> page
  private onAudio(pcm: ArrayBuffer): void {
    if (!this.answering || this.dropAudio) return;
    this.player.play(pcm, this.sampleRate);
    this.setPhase("speaking");
  }

  private onServerEvent(event: VoiceEvent): void {
    // Only an error that is the last word before a close explains that close.
    this.lastError = event.type === "error" ? event : null;
    switch (event.type) {
      case "ready":
        this.ready = true;
        this.setPhase("listening");
        break;
      case "vad":
        this.hearing = event.speaking;
        // While an answer is under way the server decides (interrupted); a cough must not cut it off.
        if (this.answering) break;
        if (event.speaking) this.silence();
        this.setPhase(event.speaking ? "hearing" : "transcribing");
        break;
      case "transcript":
        this.answering = event.text.trim() !== "";
        this.dropAudio = false;
        if (this.answering) this.setPhase("thinking");
        else this.rest();
        break;
      case "audio_start":
        this.sampleRate = event.sample_rate;
        break;
      case "sentence":
        if (!this.dropAudio) this.options.onCaption(event.text);
        break;
      case "interrupted":
        this.answering = false;
        this.silence();
        // The words that interrupted are the next question: they may already be complete.
        if (!this.hearing && event.reason === "speech") this.setPhase("transcribing");
        else this.rest();
        break;
      case "done":
        this.answering = false;
        if (!this.player.playing) this.rest();
        break;
      case "error":
        if (endsAnswer(event.code)) {
          const hadQuestion = this.answering;
          this.answering = false;
          if (!this.player.playing) this.rest();
          if (!hadQuestion) this.options.onNotice(describeVoiceError(event, this.options.isGuest));
        } else if (event.code === "tts_unavailable") {
          this.options.onNotice(describeVoiceError(event, this.options.isGuest));
        }
        break;
    }
    this.options.onEvent(event);
  }

  private onDrained(): void {
    if (!this.answering && this.phase === "speaking") this.rest();
  }

  private silence(): void {
    this.player.stop();
    this.options.onCaption("");
  }

  private rest(): void {
    this.options.onCaption("");
    this.setPhase(this.hearing ? "hearing" : "listening");
  }

  private setPhase(phase: VoicePhase): void {
    if (phase === this.phase) return;
    this.phase = phase;
    this.options.onPhase(phase);
  }
}

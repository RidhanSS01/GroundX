import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";
import type { MicrophoneHandlers } from "./microphone";
import { VoiceSession, type VoiceOptions, type VoicePhase } from "./session";

class FakeSocket {
  readyState = 0;
  binaryType = "";
  sent: (string | ArrayBuffer)[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  send(data: string | ArrayBuffer) { this.sent.push(data); }
  close() { if (this.readyState !== 3) { this.readyState = 3; this.onclose?.(); } }
  open() { this.readyState = 1; this.onopen?.(); }
  server(event: object) { this.onmessage?.({ data: JSON.stringify(event) }); }
  audio() { this.onmessage?.({ data: new ArrayBuffer(4800) }); }
  get messages() { return this.sent.filter((m): m is string => typeof m === "string").map((m) => JSON.parse(m)); }
  get frames() { return this.sent.filter((m) => typeof m !== "string").length; }
}

let socket: FakeSocket;
let mic: { handlers: MicrophoneHandlers; setMuted: Mock<(muted: boolean) => void>; stop: Mock<() => void> };
let player: { playing: boolean; played: number; stops: number; drain: () => void };
let closeContext: ReturnType<typeof vi.fn>;
let phases: VoicePhase[];
let notices: string[];
let captions: string[];
let ends: (string | null)[];
let order: string[];

function create(options: Partial<VoiceOptions> = {}, openMic?: () => Promise<never>) {
  return new VoiceSession(
    {
      url: "ws://api.test/ws/voice", conversationId: null, domains: [], isGuest: false,
      prepare: async () => { order.push("prepare"); },
      onPhase: (p) => phases.push(p), onEvent: () => {}, onLevel: () => {}, onCaption: (c) => captions.push(c),
      onNotice: (n) => notices.push(n), onEnd: (m) => ends.push(m), ...options,
    },
    {
      createContext: () => ({ resume: async () => {}, close: closeContext }) as unknown as AudioContext,
      openMicrophone: openMic ?? (async (_context, handlers) => {
        order.push("microphone");
        mic = { handlers, setMuted: vi.fn(), stop: vi.fn() };
        return mic;
      }),
      createPlayer: (_context, onDrained) => {
        const p = {
          playing: false, played: 0, stops: 0,
          play() { p.playing = true; p.played++; },
          stop() { p.playing = false; p.stops++; },
          drain() { p.playing = false; onDrained(); },
        };
        player = p;
        return p;
      },
      createSocket: () => {
        order.push("socket");
        socket = new FakeSocket();
        return socket as unknown as WebSocket;
      },
    },
  );
}

/** A session that is connected and listening. */
async function listening(options: Partial<VoiceOptions> = {}) {
  const session = create(options);
  await vi.waitFor(() => expect(order).toContain("socket"));
  socket.open();
  socket.server({ type: "ready" });
  return session;
}

function askedAndSpeaking() {
  socket.server({ type: "vad", speaking: true });
  socket.server({ type: "vad", speaking: false });
  socket.server({ type: "transcript", text: "What is a heap?" });
  socket.server({ type: "sentence", index: 0, text: "A heap is a tree." });
  socket.server({ type: "audio_start", index: 0, sample_rate: 24000 });
  socket.audio();
}

const phase = () => phases.at(-1);

beforeEach(() => {
  phases = []; notices = []; captions = []; ends = []; order = [];
  closeContext = vi.fn(async () => {});
});

describe("connecting", () => {
  it("asks for the microphone, renews the session cookie, then connects and sends start", async () => {
    await listening({ conversationId: "c1", domains: ["dsa"] });
    expect(order).toEqual(["microphone", "prepare", "socket"]);
    expect(socket.messages).toEqual([{ type: "start", sample_rate: 16000, format: "pcm_s16le", channels: 1, conversation_id: "c1", domains: ["dsa"] }]);
    expect(phase()).toBe("listening");
  });

  it("sends audio only once the server is ready", async () => {
    create();
    await vi.waitFor(() => expect(order).toContain("socket"));
    socket.open();
    mic.handlers.onFrame(new ArrayBuffer(640));
    expect(socket.frames).toBe(0);
    socket.server({ type: "ready" });
    mic.handlers.onFrame(new ArrayBuffer(640));
    expect(socket.frames).toBe(1);
  });

  it("a blocked microphone ends the session with advice and never connects", async () => {
    create({}, async () => { throw new DOMException("", "NotAllowedError"); });
    await vi.waitFor(() => expect(ends).toHaveLength(1));
    expect(ends[0]).toMatch(/microphone is blocked/);
    expect(order).not.toContain("socket");
    expect(closeContext).toHaveBeenCalled();
  });

  it("ending while the permission question is open releases the microphone when it arrives", async () => {
    const session = create();
    session.end();
    await vi.waitFor(() => expect(mic.stop).toHaveBeenCalled());
    expect(order).not.toContain("socket");
  });
});

describe("one question", () => {
  it("goes through the phases and returns to listening when the last audio has played", async () => {
    await listening();
    askedAndSpeaking();
    socket.server({ type: "done", partial: false });
    expect(phase()).toBe("speaking");                  // the server is done, the speakers are not
    player.drain();
    expect(phases).toEqual(["listening", "hearing", "transcribing", "thinking", "speaking", "listening"]);
    expect(captions.at(-1)).toBe("");
  });

  it("stays in speaking when the queue runs dry between two sentences", async () => {
    await listening();
    askedAndSpeaking();
    player.drain();
    expect(phase()).toBe("speaking");
  });

  it("goes back to listening when nothing was said", async () => {
    await listening();
    socket.server({ type: "vad", speaking: true });
    socket.server({ type: "vad", speaking: false });
    socket.server({ type: "transcript", text: " " });
    expect(phase()).toBe("listening");
  });

  it.each(["rate_limited", "answer_unavailable", "unavailable"])("an error that replaces the answer (%s) frees the turn: no done follows", async (code) => {
    await listening();
    socket.server({ type: "transcript", text: "What is a heap?" });
    socket.server({ type: "error", code, message: "" });
    expect(phase()).toBe("listening");
    expect(ends).toEqual([]);
  });

  it("says so when the speech could not be transcribed", async () => {
    await listening();
    socket.server({ type: "vad", speaking: true });
    socket.server({ type: "vad", speaking: false });
    socket.server({ type: "error", code: "stt_unavailable", message: "" });
    expect(phase()).toBe("listening");
    expect(notices).toEqual(["Your speech could not be transcribed. Please say it again."]);
  });
});

describe("interrupting", () => {
  it("talking over the answer silences it at once and waits for the new question", async () => {
    await listening();
    askedAndSpeaking();
    socket.server({ type: "vad", speaking: true });
    expect(player.playing).toBe(true);                 // not yet: it may be a cough
    socket.server({ type: "interrupted", reason: "speech" });
    expect(player.playing).toBe(false);
    expect(phase()).toBe("hearing");
    socket.server({ type: "vad", speaking: false });
    expect(phase()).toBe("transcribing");
  });

  it("the Stop button silences at once and ignores audio still on its way", async () => {
    const session = await listening();
    askedAndSpeaking();
    session.interrupt();
    expect(player.playing).toBe(false);
    expect(socket.messages.at(-1)).toEqual({ type: "interrupt" });
    socket.audio();
    expect(player.playing).toBe(false);
    socket.server({ type: "interrupted", reason: "client" });
    expect(phase()).toBe("listening");
    askedAndSpeaking();
    expect(player.playing).toBe(true);                 // the next answer is heard again
  });

  it("works on the last words too, after the server has finished", async () => {
    const session = await listening();
    askedAndSpeaking();
    socket.server({ type: "done", partial: false });
    session.interrupt();
    expect(phase()).toBe("listening");
    expect(socket.messages.some((m) => m.type === "interrupt")).toBe(false);

    askedAndSpeaking();
    socket.server({ type: "done", partial: false });
    socket.server({ type: "vad", speaking: true });
    expect(player.playing).toBe(false);
    expect(phase()).toBe("hearing");
  });
});

describe("ending", () => {
  it("releases everything once, and tells the server", async () => {
    const session = await listening();
    session.end();
    session.end();
    expect(socket.messages.at(-1)).toEqual({ type: "stop" });
    expect(mic.stop).toHaveBeenCalledTimes(1);
    expect(closeContext).toHaveBeenCalledTimes(1);
    expect(ends).toEqual([null]);
  });

  it("explains a close with the error that came just before it", async () => {
    await listening({ isGuest: true });
    socket.server({ type: "error", code: "voice_limit", message: "", retry_after_s: 7200 });
    socket.close();
    expect(ends[0]).toMatch(/today's voice allowance.*120 minutes|2 hours/);
    expect(ends[0]).toMatch(/Sign up/);
    expect(mic.stop).toHaveBeenCalled();
  });

  it("reports a dropped connection, and a connection that never worked", async () => {
    await listening();
    socket.close();
    expect(ends[0]).toMatch(/connection was lost/);
    order = [];
    create();
    await vi.waitFor(() => expect(order).toContain("socket"));
    socket.close();
    expect(ends[1]).toMatch(/Could not connect/);
  });

  it("an unplugged microphone ends the session", async () => {
    await listening();
    mic.handlers.onLost();
    expect(ends).toEqual(["The microphone was disconnected."]);
  });
});

it("mute reaches the microphone, also when it is pressed before the microphone opens", async () => {
  const session = create();
  session.setMuted(true);
  await vi.waitFor(() => expect(order).toContain("socket"));
  expect(mic.setMuted).toHaveBeenLastCalledWith(true);
  session.setMuted(false);
  expect(mic.setMuted).toHaveBeenLastCalledWith(false);
});

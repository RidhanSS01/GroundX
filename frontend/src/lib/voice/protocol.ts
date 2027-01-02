import { formatWait } from "@/lib/rateLimit";
import type { GatewayInfo, RetrievalInfo, Source, VoiceMetrics } from "@/lib/types";

/** Server messages of docs/voice-protocol.md, version 1 (only the fields the page reads). */
export type VoiceEvent =
  | { type: "ready" }
  | { type: "vad"; speaking: boolean }
  | { type: "transcript"; text: string }
  | { type: "meta"; conversation_id: string | null; query_id: string; rewritten_query: string | null }
  | { type: "sources"; sources: Source[]; retrieval: RetrievalInfo | null; gateway: GatewayInfo | null }
  | { type: "answer_delta"; text: string }
  | { type: "sentence"; index: number; text: string }
  | { type: "audio_start"; index: number; sample_rate: number }
  | { type: "audio_end"; index: number }
  | { type: "interrupted"; reason: "speech" | "client" }
  | ({ type: "metrics" } & VoiceMetrics)
  | { type: "done"; query_id: string; partial: boolean; gateway: GatewayInfo | null }
  | VoiceErrorEvent;

export interface VoiceErrorEvent {
  type: "error";
  code: string;
  message: string;
  scope?: "burst" | "daily" | "concurrency" | "edge";
  retry_after_s?: number;
}

/** After one of these the question gets no (more) answer, and no `done` follows. The session goes on. */
const ENDS_ANSWER = new Set(["stt_unavailable", "rate_limited", "answer_unavailable", "unavailable"]);
export const endsAnswer = (code: string) => ENDS_ANSWER.has(code);

export function voiceUrl(apiBase: string): string {
  return `${apiBase.replace(/^http/, "ws").replace(/\/$/, "")}/ws/voice`;
}

/** What to tell the person for a server error code. */
export function describeVoiceError(error: Pick<VoiceErrorEvent, "code" | "retry_after_s">, isGuest: boolean): string {
  switch (error.code) {
    case "voice_limit": {
      const wait = error.retry_after_s ? ` It resets in about ${formatWait(error.retry_after_s)}.` : "";
      return `You have used today's voice allowance.${wait} You can keep typing questions.${isGuest ? " Sign up for a higher allowance." : ""}`;
    }
    case "too_many_sessions":
      return "Voice mode is already open in another tab or device. End it there, then try again.";
    case "voice_unavailable":
      return "Voice is not available on the server right now. You can type your question instead.";
    case "session_time_limit":
      return "Voice mode ended because it reached its time limit. Start it again to go on.";
    case "idle_timeout":
      return "Voice mode ended because nothing was heard for a while.";
    case "conversation_not_found":
      return "This conversation no longer exists. Start a new chat to use voice.";
    case "stt_unavailable":
      return "Your speech could not be transcribed. Please say it again.";
    case "tts_unavailable":
      return "The answer could not be spoken, but it is on screen.";
    case "answer_unavailable":
      return "No answer could be written right now. Please try again.";
    case "unavailable":
      return "Voice is busy right now. Please try again in a moment.";
    default:
      return "Voice mode stopped because of a problem. Please start it again.";
  }
}

/** What to tell the person when the microphone could not be opened. */
export function describeMicrophoneError(err: unknown): string {
  const name = err instanceof DOMException ? err.name : "";
  if (name === "NotAllowedError") return "The microphone is blocked. Allow it for this site in your browser's settings, then try again.";
  if (name === "NotFoundError") return "No microphone was found. Connect one, then try again.";
  if (name === "NotReadableError") return "The microphone could not be opened. Another app may be using it.";
  if (name === "SecurityError") return "The microphone only works on a secure page (https, or localhost).";
  return "The microphone could not be started. Please try again.";
}

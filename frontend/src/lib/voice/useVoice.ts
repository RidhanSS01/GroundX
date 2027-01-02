import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE, apiFetch } from "@/lib/api";
import { voiceUrl, type VoiceEvent } from "./protocol";
import { VoiceSession, type VoicePhase } from "./session";

interface Options {
  isGuest: boolean;
  onEvent: (event: VoiceEvent) => void;
  /** Voice mode is over (ended by the person, the server or a lost connection). */
  onEnd: () => void;
}

export function useVoice({ isGuest, onEvent, onEnd }: Options) {
  const [phase, setPhase] = useState<VoicePhase | null>(null);      // null: voice mode is off
  const [muted, setMuted] = useState(false);
  const [caption, setCaption] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const meterRef = useRef<HTMLSpanElement>(null);
  const sessionRef = useRef<VoiceSession | null>(null);
  const handlers = useRef({ onEvent, onEnd });
  useEffect(() => {
    handlers.current = { onEvent, onEnd };
  }, [onEvent, onEnd]);

  /** Call from a click: the browser only allows sound after one. */
  const start = useCallback(
    (conversationId: string | null, domains: string[]) => {
      if (sessionRef.current) return;
      setNotice(null);
      setMuted(false);
      setCaption("");
      setPhase("connecting");
      sessionRef.current = new VoiceSession({
        url: voiceUrl(API_BASE), conversationId, domains, isGuest,
        // Any signed-in request renews an expired session cookie, which a WebSocket cannot do itself.
        prepare: () => (isGuest ? Promise.resolve() : apiFetch("/api/auth/me")),
        onPhase: setPhase,
        onCaption: setCaption,
        onNotice: setNotice,
        onEvent: (event) => {
          if (event.type === "transcript") setNotice(null);
          handlers.current.onEvent(event);
        },
        // Written straight to the element: 50 updates a second should not re-render the chat.
        onLevel: (level) => meterRef.current?.style.setProperty("--level", level.toFixed(2)),
        onEnd: (message) => {
          sessionRef.current = null;
          setPhase(null);
          setNotice(message);
          handlers.current.onEnd();
        },
      });
    },
    [isGuest],
  );

  const stop = useCallback(() => sessionRef.current?.end(), []);
  const interrupt = useCallback(() => sessionRef.current?.interrupt(), []);
  const finishSpeaking = useCallback(() => sessionRef.current?.finishSpeaking(), []);
  const dismissNotice = useCallback(() => setNotice(null), []);
  const toggleMuted = useCallback(() => {
    sessionRef.current?.setMuted(!muted);
    setMuted(!muted);
  }, [muted]);

  // Leaving the chat closes the microphone.
  useEffect(() => stop, [stop]);

  return { phase, muted, caption, notice, meterRef, start, stop, interrupt, finishSpeaking, toggleMuted, dismissNotice };
}

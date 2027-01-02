"use client";

import { Check, Mic, MicOff, Square, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import type { VoicePhase } from "@/lib/voice/session";

interface Props {
  phase: VoicePhase;
  muted: boolean;
  caption: string;
  meterRef: React.RefObject<HTMLSpanElement | null>;
  onInterrupt: () => void;
  onFinishSpeaking: () => void;
  onToggleMuted: () => void;
  onEnd: () => void;
}

const LABEL: Record<VoicePhase, string> = {
  connecting: "Connecting…",
  listening: "Listening",
  hearing: "Hearing you…",
  transcribing: "Writing down what you said…",
  thinking: "Finding an answer…",
  speaking: "Speaking",
};

const HINT: Record<VoicePhase, string> = {
  connecting: "Allow the microphone if your browser asks.",
  listening: "Ask your question out loud, in English.",
  hearing: "Pause when you are done.",
  transcribing: "",
  thinking: "",
  speaking: "Talk to interrupt.",
};

/** Takes the composer's place while voice mode is on. */
export default function VoiceBar({ phase, muted, caption, meterRef, onInterrupt, onFinishSpeaking, onToggleMuted, onEnd }: Props) {
  const endRef = useRef<HTMLButtonElement>(null);
  useEffect(() => endRef.current?.focus(), []);      // the button that opened this is gone: keep the keyboard here

  const answering = phase === "thinking" || phase === "speaking";
  const quiet = muted && (phase === "listening" || phase === "hearing");
  const label = quiet ? "Microphone muted" : LABEL[phase];
  const hint = quiet ? "Unmute to ask a question." : phase === "speaking" && caption ? caption : muted && phase === "speaking" ? "" : HINT[phase];

  return (
    <section aria-label="Voice mode" className="flex w-full max-w-[760px] flex-col gap-3 rounded-[14px] border border-border-strong bg-card p-3">
      <div className="flex items-center gap-3">
        <span ref={meterRef} aria-hidden className="relative flex size-10 shrink-0 items-center justify-center rounded-full bg-accent-soft text-brand">
          <span className="absolute inset-0 rounded-full border-2 border-brand transition-transform duration-75" style={{ transform: "scale(calc(1 + var(--level, 0) * 0.3))", opacity: "calc(0.25 + var(--level, 0))" }} />
          {muted ? <MicOff className="size-[18px]" /> : <Mic className="size-[18px]" />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium">{label}</p>
          <p className="truncate text-[13px] text-text-muted">{hint || "\u00a0"}</p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {answering && (
          <Button type="button" variant="outline" onClick={onInterrupt} className="h-10 rounded-lg border-border-strong bg-panel px-3 text-[13px]">
            <Square className="size-3.5 fill-current" aria-hidden /> Stop answer
          </Button>
        )}
        {phase === "hearing" && !muted && (
          <Button type="button" variant="outline" onClick={onFinishSpeaking} className="h-10 rounded-lg border-border-strong bg-panel px-3 text-[13px]">
            <Check aria-hidden /> I&apos;m done
          </Button>
        )}
        <Button
          type="button" variant="outline" aria-pressed={muted} onClick={onToggleMuted}
          className="ml-auto h-10 rounded-lg border-border-strong bg-panel px-3 text-[13px]"
        >
          {muted ? <Mic aria-hidden /> : <MicOff aria-hidden />} Mute
        </Button>
        <Button ref={endRef} type="button" onClick={onEnd} className="h-10 rounded-lg bg-inverse-bg px-3 text-[13px] text-inverse-text hover:bg-inverse-bg/90">
          <X aria-hidden /> End voice mode
        </Button>
      </div>
    </section>
  );
}

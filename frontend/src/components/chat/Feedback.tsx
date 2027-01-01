"use client";

import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch, jsonBody } from "@/lib/api";
import { FEEDBACK_REASONS, type FeedbackReason } from "@/lib/types";
import { cn } from "@/lib/utils";

type State = "idle" | "choosing" | "sending" | "up" | "down" | "error";

/** Thumbs up / thumbs down. Down asks why (a reason is required by the API) and takes an optional note. */
export default function Feedback({ queryId }: { queryId: string }) {
  const [state, setState] = useState<State>("idle");
  const [reason, setReason] = useState<FeedbackReason | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const send = async (body: object, done: "up" | "down") => {
    setState("sending");
    setError(null);
    try {
      const resp = await apiFetch(`/api/feedback/${queryId}`, { method: "POST", ...jsonBody(body) });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      setState(done);
    } catch (err) {
      setError(`Could not save feedback (${String(err)})`);
      setState("error");
    }
  };

  const choosing = state === "choosing" || state === "error" || (state === "sending" && reason !== null);
  const iconButton = "size-9 rounded-md border border-border text-text-muted hover:text-text";

  return (
    <>
      <Button
        variant="ghost" size="icon" className={cn(iconButton, state === "up" && "border-brand text-brand")}
        aria-label="Helpful" aria-pressed={state === "up"} disabled={state === "sending" || state === "up" || state === "down"}
        onClick={() => send({ rating: "up" }, "up")}
      >
        <ThumbsUp aria-hidden />
      </Button>
      <Button
        variant="ghost" size="icon" className={cn(iconButton, (choosing || state === "down") && "border-brand text-brand")}
        aria-label="Not helpful" aria-pressed={state === "down"} aria-expanded={choosing}
        disabled={state === "sending" || state === "up" || state === "down"}
        onClick={() => setState("choosing")}
      >
        <ThumbsDown aria-hidden />
      </Button>
      {(state === "up" || state === "down") && (
        <span role="status" className="text-xs text-text-muted">
          Thanks, your feedback was recorded.
        </span>
      )}
      {choosing && (
        <form
          className="basis-full space-y-3 rounded-lg border border-border bg-card p-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (reason) send({ rating: "down", reason, note: note.trim() }, "down");
          }}
        >
          <fieldset className="space-y-1.5">
            <legend className="mb-1 text-xs font-medium text-text-2">What went wrong?</legend>
            {FEEDBACK_REASONS.map((r) => (
              <label key={r.value} className="flex items-center gap-2 text-sm">
                <input
                  type="radio" name={`reason-${queryId}`} value={r.value} checked={reason === r.value}
                  onChange={() => setReason(r.value)} className="accent-[var(--accent)]"
                />
                {r.label}
              </label>
            ))}
          </fieldset>
          <Textarea
            value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional note" rows={2}
            aria-label="Optional note" className="border-border-strong bg-panel text-sm"
          />
          {error && <p role="alert" className="text-xs text-danger-fg">{error}</p>}
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={!reason || state === "sending"} className="text-on-brand">
              {state === "sending" ? "Sending…" : "Submit"}
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setState("idle")}>
              Cancel
            </Button>
          </div>
        </form>
      )}
    </>
  );
}

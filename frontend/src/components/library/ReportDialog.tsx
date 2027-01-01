"use client";

import { Flag } from "lucide-react";
import { useId, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch, jsonBody } from "@/lib/api";

export const REPORT_REASONS = [
  { value: "incorrect", label: "Something is wrong" },
  { value: "outdated", label: "It is out of date" },
  { value: "unclear", label: "It is hard to follow" },
  { value: "missing", label: "Something is missing" },
] as const;

type Reason = (typeof REPORT_REASONS)[number]["value"];
const NOTE_MAX = 1000;

export default function ReportDialog({ domain, topic, title }: { domain: string; topic: string; title: string }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<Reason | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const noteId = useId();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!reason || busy) return;
    setBusy(true);
    setError(null);
    try {
      const resp = await apiFetch(`/api/kb/docs/${domain}/${topic}/report`, { method: "POST", ...jsonBody({ reason, note }) });
      if (resp.ok) {
        toast.success("Thanks. A reviewer will take a look.");
        setOpen(false);
        setReason(null);
        setNote("");
      } else if (resp.status === 429) {
        setError("You have sent a lot of reports. Please try again later.");
      } else {
        setError("The report could not be sent. Please try again.");
      }
    } catch {
      setError("The report could not be sent. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" className="h-10 gap-2 border-border-strong px-3.5" />}>
        <Flag aria-hidden /> Report a problem
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Report a problem</DialogTitle>
            <DialogDescription>What is wrong with &ldquo;{title}&rdquo;? A reviewer reads every report.</DialogDescription>
          </DialogHeader>
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-medium">Problem</legend>
            {REPORT_REASONS.map((r) => (
              <label key={r.value} className="flex min-h-10 cursor-pointer items-center gap-2.5 rounded-lg border border-border px-3 text-sm has-[:checked]:border-brand has-[:checked]:bg-accent-soft">
                <input type="radio" name="reason" value={r.value} checked={reason === r.value} onChange={() => setReason(r.value)} className="accent-[var(--accent)]" />
                {r.label}
              </label>
            ))}
          </fieldset>
          <div className="flex flex-col gap-1.5">
            <label htmlFor={noteId} className="text-sm font-medium">Details <span className="font-normal text-text-muted">(optional)</span></label>
            <Textarea id={noteId} value={note} maxLength={NOTE_MAX} rows={4} onChange={(e) => setNote(e.target.value)} placeholder="Which section? What should it say?" />
            <span className="self-end text-xs text-text-muted">{note.length} / {NOTE_MAX}</span>
          </div>
          {error && <p role="alert" className="rounded-lg border border-danger-border bg-danger-bg px-3 py-2 text-sm text-danger-fg">{error}</p>}
          <DialogFooter>
            <Button type="submit" disabled={!reason || busy} className="h-10 bg-brand px-4 font-semibold text-on-brand hover:bg-brand/90">
              {busy ? "Sending…" : "Send report"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

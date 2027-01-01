"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { apiJson, jsonBody } from "@/lib/api";
import type { TriageFields } from "@/lib/admin";

/** Note box plus triage / reopen, shared by the feedback and KB-report lists. */
export default function TriageControls({
  path, item, onChange,
}: { path: string; item: TriageFields; onChange: (next: TriageFields) => void }) {
  const [note, setNote] = useState(item.admin_note);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(status: TriageFields["status"]) {
    setBusy(true);
    setError(null);
    try {
      const res = await apiJson<TriageFields>(path, { method: "PATCH", ...jsonBody({ status, admin_note: note }) });
      if (res.ok) onChange({ status, admin_note: note.trim() });
      else setError("Could not save. Try again.");
    } catch {
      setError("Could not save. Check your connection.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-3 flex flex-col gap-2">
      <label className="text-xs font-medium text-text-2" htmlFor={`${path}-note`}>Admin note</label>
      <Textarea id={`${path}-note`} value={note} rows={2} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder="What was done, or why not" />
      <div className="flex flex-wrap items-center gap-2">
        {item.status === "untriaged" ? (
          <Button onClick={() => save("triaged")} disabled={busy} className="h-9 bg-brand px-3 text-[13px] font-semibold text-on-brand hover:bg-brand/90">Mark triaged</Button>
        ) : (
          <Button variant="outline" onClick={() => save("untriaged")} disabled={busy} className="h-9 border-border-strong px-3 text-[13px]">Reopen</Button>
        )}
        <Button variant="ghost" onClick={() => save(item.status)} disabled={busy || note.trim() === item.admin_note} className="h-9 px-3 text-[13px]">Save note</Button>
        {error && <span role="alert" className="text-xs text-danger-fg">{error}</span>}
      </div>
    </div>
  );
}

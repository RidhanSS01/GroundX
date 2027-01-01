"use client";

import { Download } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { apiFetch, jsonBody } from "@/lib/api";
import type { User } from "@/lib/types";
import Section, { Notice } from "./Section";

export function emailMatches(typed: string, email: string): boolean {
  return typed.trim().toLowerCase() === email.toLowerCase();
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function DataSection({ user }: { user: User }) {
  const router = useRouter();
  const { logout } = useAuth();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [password, setPassword] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [needsSignIn, setNeedsSignIn] = useState(false);

  async function exportData() {
    setExporting(true);
    setExportError(null);
    try {
      const resp = await apiFetch("/api/me/export");
      if (!resp.ok) throw new Error(String(resp.status));
      const name = /filename="([^"]+)"/.exec(resp.headers.get("content-disposition") ?? "")?.[1] ?? "groundx-export.json";
      downloadBlob(await resp.blob(), name);
    } catch {
      setExportError("The export failed. Please try again.");
    } finally {
      setExporting(false);
    }
  }

  async function deleteAccount(e: React.FormEvent) {
    e.preventDefault();
    if (!emailMatches(typed, user.email) || deleting) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      const resp = await apiFetch("/api/me", { method: "DELETE", ...jsonBody(user.has_password ? { password } : {}) });
      if (resp.ok) {
        await logout();
        router.replace("/");
        return;
      }
      const detail = ((await resp.json().catch(() => ({}))) as { detail?: string }).detail ?? "";
      if (resp.status === 403 && /sign in again/i.test(detail)) {
        setNeedsSignIn(true);
        setDeleteError("For your safety, sign in again and then delete the account.");
      } else if (resp.status === 403) {
        setDeleteError("That password is not right.");
      } else {
        setDeleteError("The account could not be deleted. Please try again.");
      }
    } catch {
      setDeleteError("The account could not be deleted. Check your connection.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <>
      <Section id="data" title="Your data" description="Everything GroundX stores about you: profile, conversations with their messages, and your feedback. No password hash or session token is included.">
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="outline" onClick={exportData} disabled={exporting} className="h-10 gap-2 border-border-strong px-4">
            <Download aria-hidden /> {exporting ? "Preparing…" : "Export my data"}
          </Button>
        </div>
        {exportError && <Notice tone="error">{exportError}</Notice>}
      </Section>

      <Section id="delete" tone="danger" title="Delete account" description="Removes your account, conversations, feedback and sessions. This cannot be undone.">
        <div>
          <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (!o) { setTyped(""); setPassword(""); setDeleteError(null); setNeedsSignIn(false); } }}>
            <DialogTrigger render={<Button variant="outline" className="h-10 border-danger-border px-4 text-danger-fg hover:bg-danger-bg" />}>
              Delete my account…
            </DialogTrigger>
            <DialogContent>
              <form onSubmit={deleteAccount} className="flex flex-col gap-4">
                <DialogHeader>
                  <DialogTitle>Delete your account?</DialogTitle>
                  <DialogDescription>
                    This permanently deletes your conversations, feedback and sign-in. To confirm, type your email address: <span className="font-mono text-text">{user.email}</span>
                  </DialogDescription>
                </DialogHeader>
                <div className="flex flex-col gap-1.5">
                  <label htmlFor="confirm-email" className="text-sm font-medium">Your email</label>
                  <Input id="confirm-email" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className="h-10" />
                </div>
                {user.has_password && (
                  <div className="flex flex-col gap-1.5">
                    <label htmlFor="confirm-password" className="text-sm font-medium">Password</label>
                    <Input id="confirm-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" className="h-10" />
                  </div>
                )}
                {deleteError && <Notice tone="error">{deleteError}</Notice>}
                <DialogFooter>
                  {needsSignIn ? (
                    <Button type="button" onClick={async () => { await logout(); router.replace("/login?next=/account"); }} className="h-10 bg-brand px-4 font-semibold text-on-brand">
                      Sign in again
                    </Button>
                  ) : (
                    <Button
                      type="submit" disabled={!emailMatches(typed, user.email) || (user.has_password && !password) || deleting}
                      className="h-10 border border-danger-border bg-danger-bg px-4 font-semibold text-danger-fg hover:bg-danger-bg/80"
                    >
                      {deleting ? "Deleting…" : "Delete account forever"}
                    </Button>
                  )}
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        </div>
      </Section>
    </>
  );
}

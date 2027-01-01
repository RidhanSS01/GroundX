"use client";

import { BadgeCheck, BadgeX } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { refreshKb } from "@/app/actions";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import { apiFetch, apiJson, jsonBody } from "@/lib/api";

/**
 * Admins in the dev environment can mark a document reviewed or unreviewed while studying it.
 * The server refuses this outside dev (reviews happen in git there), so the button is only
 * offered when the server says the toggle is enabled.
 */
export default function ReviewToggle({ domain, topic, reviewed }: { domain: string; topic: string; reviewed: boolean }) {
  const { user } = useAuth();
  const router = useRouter();
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const isAdmin = user?.role === "admin";

  useEffect(() => {
    if (!isAdmin) return;
    let cancelled = false;
    void apiJson<{ review_enabled: boolean }>("/api/admin/kb").then((res) => {
      if (!cancelled && res.ok) setEnabled(res.data.review_enabled);
    });
    return () => {
      cancelled = true;
    };
  }, [isAdmin]);

  if (!isAdmin || !enabled) return null;

  async function toggle() {
    setBusy(true);
    try {
      const resp = await apiFetch("/api/admin/kb/review", { method: "POST", ...jsonBody({ domain, topic, reviewed: !reviewed }) });
      if (!resp.ok) {
        toast.error(resp.status === 403 ? "Reviewing from the web is only available in dev." : "Could not change the review state.");
        return;
      }
      toast.success(reviewed ? "Marked unreviewed." : "Marked reviewed.");
      await refreshKb();
      router.refresh();
    } catch {
      toast.error("Could not change the review state.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Button variant="outline" onClick={toggle} disabled={busy} className="h-10 gap-2 border-border-strong px-3.5">
      {reviewed ? <BadgeX aria-hidden /> : <BadgeCheck aria-hidden />}
      {busy ? "Saving…" : reviewed ? "Mark unreviewed" : "Mark reviewed"}
    </Button>
  );
}

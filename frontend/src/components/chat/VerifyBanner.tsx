"use client";

import { useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch } from "@/lib/api";

/** Shown to signed-in users whose email is not verified yet. */
export default function VerifyBanner() {
  const { user } = useAuth();
  const [message, setMessage] = useState<string | null>(null);
  if (!user || user.email_verified) return null;

  const resend = async () => {
    const resp = await apiFetch("/api/auth/verify-email/request", { method: "POST" });
    setMessage(resp.ok ? "Verification email sent." : "Could not send the email. Try again later.");
  };

  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-warning-border bg-card px-4 py-2 text-xs text-warning sm:px-6">
      <span>Verify your email address to secure your account.</span>
      <button type="button" onClick={resend} className="underline underline-offset-3">Resend email</button>
      {message && <span role="status" className="text-text-2">{message}</span>}
    </div>
  );
}

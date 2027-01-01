"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { apiJson, jsonBody } from "@/lib/api";
import { useAuth } from "./AuthProvider";
import { authLink, AuthLayout, FormMessage, type Benefit } from "./AuthForm";

const BENEFITS: Benefit[] = [
  { title: "Proves it is you", body: "A verified address lets us reach you for password resets." },
  { title: "Safer GitHub linking", body: "Only verified emails can be linked to a GitHub sign-in." },
];

export default function VerifyEmail() {
  const token = useSearchParams().get("token");
  const { refreshUser } = useAuth();
  const [state, setState] = useState<"working" | "ok" | "failed">(token ? "working" : "failed");

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    (async () => {
      const res = await apiJson("/api/auth/verify-email/confirm", { method: "POST", noRefresh: true, ...jsonBody({ token }) });
      if (cancelled) return;
      setState(res.ok ? "ok" : "failed");
      if (res.ok) await refreshUser();
    })();
    return () => {
      cancelled = true;
    };
  }, [token, refreshUser]);

  return (
    <AuthLayout title="Verify your email" eyebrow="YOUR ACCOUNT" headline="One quick step." benefits={BENEFITS}>
      {state === "working" && <p className="text-sm text-text-muted" role="status">Verifying…</p>}
      {state === "ok" && (
        <>
          <FormMessage kind="info">Your email address is verified.</FormMessage>
          <Link href="/chat" className={authLink}>Continue</Link>
        </>
      )}
      {state === "failed" && (
        <FormMessage kind="error">This verification link is invalid or has expired. Sign in and request a new one from your account menu.</FormMessage>
      )}
    </AuthLayout>
  );
}

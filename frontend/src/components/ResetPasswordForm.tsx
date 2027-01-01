"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { apiJson, jsonBody } from "@/lib/api";
import { errorText } from "@/lib/authErrors";
import { authLink, AuthLayout, Field, Form, FormMessage, PrimaryButton, type Benefit } from "./AuthForm";

const BENEFITS: Benefit[] = [
  { title: "One-hour links", body: "A reset link works once and expires after an hour." },
  { title: "Everywhere signed out", body: "Changing your password signs out every device, so a stolen session ends." },
  { title: "Nothing revealed", body: "We never confirm whether an email has an account." },
];

export default function ResetPasswordForm() {
  const token = useSearchParams().get("token");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  const run = async (path: string, body: unknown, onOk: (data: { message?: string }) => void, failure: string) => {
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const res = await apiJson<{ message?: string }>(path, { method: "POST", noRefresh: true, ...jsonBody(body) });
      if (res.ok) onOk(res.data ?? {});
      else setError(errorText(res.status, res.data, failure));
    } catch {
      setError("Could not reach the server.");
    } finally {
      setBusy(false);
    }
  };

  if (token) {
    return (
      <AuthLayout title="Choose a new password" eyebrow="ACCOUNT RECOVERY" headline="Back in, safely." benefits={BENEFITS}>
        {done ? (
          <>
            <FormMessage kind="info">Your password was changed and every device was signed out.</FormMessage>
            <Link href="/login" className={authLink}>Sign in</Link>
          </>
        ) : (
          <Form
            onSubmit={() =>
              run("/api/auth/password-reset/confirm", { token, new_password: password }, () => setDone(true),
                "This reset link is invalid or has expired.")
            }
          >
            <Field label="New password" type="password" value={password} onChange={setPassword} autoComplete="new-password" hint="10 to 128 characters." />
            {error && <FormMessage kind="error">{error}</FormMessage>}
            <PrimaryButton busy={busy} busyLabel="Saving…">Change password</PrimaryButton>
          </Form>
        )}
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Reset your password" subtitle="We will email you a link." eyebrow="ACCOUNT RECOVERY" headline="Back in, safely." benefits={BENEFITS}>
      <Form
        onSubmit={() =>
          run("/api/auth/password-reset/request", { email }, (d) =>
            setInfo(d.message ?? "If that account exists, a reset link is on its way."), "Could not send the link.")
        }
      >
        <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" />
        {error && <FormMessage kind="error">{error}</FormMessage>}
        {info && <FormMessage kind="info">{info}</FormMessage>}
        <PrimaryButton busy={busy} busyLabel="Sending…">Send reset link</PrimaryButton>
      </Form>
      <p className="text-center text-text-muted">
        <Link href="/login" className={authLink}>Back to sign in</Link>
      </p>
    </AuthLayout>
  );
}

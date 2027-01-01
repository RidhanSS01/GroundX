"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { API_BASE, apiJson, jsonBody } from "@/lib/api";
import { errorText } from "@/lib/authErrors";
import { GITHUB_ERRORS, safeNext } from "@/lib/next";
import { useAuth } from "./AuthProvider";
import {
  authLink, AuthLayout, Divider, Field, Form, FormMessage, GitHubButton, PrimaryButton, type Benefit,
} from "./AuthForm";

const BENEFITS: Benefit[] = [
  { title: "Short-lived sessions", body: "Access expires every 15 minutes and refresh tokens rotate on each use, so a stolen one is detected." },
  { title: "GitHub sees almost nothing", body: "Sign-in reads only your public profile and email. No repository access, ever." },
  { title: "Delete it any time", body: "Your account, history and feedback can be removed, and removal is permanent." },
];

export default function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { refreshUser, refreshUsage } = useAuth();
  const next = safeNext(params.get("next"));
  const githubError = params.get("error");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiJson("/api/auth/login", {
        method: "POST", noRefresh: true, ...jsonBody({ email, password }),
      });
      if (!res.ok) {
        setError(res.status === 401 ? "Invalid email or password." : errorText(res.status, res.data, "Could not sign in."));
        return;
      }
      await Promise.all([refreshUser(), refreshUsage()]);
      router.replace(next === "/" ? "/chat" : next);
    } catch {
      setError("Could not reach the server.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      title="Sign in" subtitle="Welcome back. Pick up where you left off."
      eyebrow="YOUR ACCOUNT" headline="Your study history, private to you." benefits={BENEFITS}
    >
      {githubError && <FormMessage kind="error">{GITHUB_ERRORS[githubError] ?? "Sign-in failed."}</FormMessage>}
      <GitHubButton href={`${API_BASE}/api/auth/github/start?next=${encodeURIComponent(next)}`} />
      <Divider>or with email</Divider>
      <Form onSubmit={submit}>
        <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" />
        <Field
          label="Password" type="password" value={password} onChange={setPassword} autoComplete="current-password"
          labelAside={<Link href="/reset-password" className={`text-[13px] ${authLink}`}>Forgot password?</Link>}
        />
        {error && <FormMessage kind="error">{error}</FormMessage>}
        <PrimaryButton busy={busy} busyLabel="Signing in…">Sign in</PrimaryButton>
      </Form>
      <p className="text-center text-text-muted">
        New here? <Link href="/signup" className={authLink}>Create an account</Link>
      </p>
      <p className="text-center text-[13px] text-text-subtle">
        <Link href="/chat" className={authLink}>Continue as a guest</Link> · a few questions a day
      </p>
    </AuthLayout>
  );
}

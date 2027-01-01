"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { API_BASE, apiJson, jsonBody } from "@/lib/api";
import { errorText } from "@/lib/authErrors";
import { useAuth } from "./AuthProvider";
import {
  authLink, AuthLayout, Divider, Field, Form, FormMessage, GitHubButton, PrimaryButton, type Benefit,
} from "./AuthForm";

const BENEFITS: Benefit[] = [
  { title: "Higher daily limits", body: "Accounts get a larger daily and burst allowance than guests." },
  { title: "Conversations that stay", body: "Your chats are saved to your account, so you can pick them up on any device." },
  { title: "Private by default", body: "Your history and feedback are visible only to you." },
];

export default function SignupForm() {
  const router = useRouter();
  const { refreshUser, refreshUsage } = useAuth();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const res = await apiJson<{ message?: string }>("/api/auth/signup", {
        method: "POST", noRefresh: true,
        ...jsonBody({ email, password, display_name: displayName }),
      });
      if (res.status === 201) {
        await Promise.all([refreshUser(), refreshUsage()]);
        router.replace("/chat");
      } else if (res.status === 202) {
        setInfo(res.data?.message ?? "Check your inbox for next steps.");
      } else {
        setError(errorText(res.status, res.data, "Could not create the account."));
      }
    } catch {
      setError("Could not reach the server.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      title="Create your account" subtitle="Free, with higher limits than guests."
      eyebrow="NEW ACCOUNT" headline="Keep your study history." benefits={BENEFITS}
    >
      <GitHubButton href={`${API_BASE}/api/auth/github/start?next=/chat`} />
      <Divider>or with email</Divider>
      <Form onSubmit={submit}>
        <Field label="Name" value={displayName} onChange={setDisplayName} autoComplete="name" />
        <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" />
        <Field
          label="Password" type="password" value={password} onChange={setPassword} autoComplete="new-password"
          hint="10 to 128 characters. Length matters more than symbols."
        />
        {error && <FormMessage kind="error">{error}</FormMessage>}
        {info && <FormMessage kind="info">{info}</FormMessage>}
        <PrimaryButton busy={busy} busyLabel="Creating account…">Sign up</PrimaryButton>
      </Form>
      <p className="text-center text-text-muted">
        Already have an account? <Link href="/login" className={authLink}>Sign in</Link>
      </p>
    </AuthLayout>
  );
}

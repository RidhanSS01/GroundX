"use client";

import { Check } from "lucide-react";
import Link from "next/link";
import type { FormEvent, ReactNode } from "react";
import { useId } from "react";
import Logo from "@/components/chat/Logo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export interface Benefit {
  title: string;
  body: string;
}

/** Split layout from the sign-in mockup: form on the left, a benefits panel on the right (hidden under 1024 px). */
export function AuthLayout({
  title, subtitle, eyebrow, headline, benefits, children,
}: {
  title: string;
  subtitle?: string;
  eyebrow: string;
  headline: string;
  benefits: Benefit[];
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-dvh bg-bg text-text">
      <section className="flex min-w-0 flex-1 flex-col px-6 py-7 sm:px-8">
        <Link href="/chat" className="flex min-h-11 items-center gap-2.5 self-start">
          <Logo />
          <span className="text-[17px] font-semibold">GroundX</span>
        </Link>
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="flex w-full max-w-[380px] flex-col gap-[18px]">
            <div className="flex flex-col gap-1.5">
              <h1 className="text-[28px] font-semibold tracking-tight">{title}</h1>
              {subtitle && <p className="text-text-muted">{subtitle}</p>}
            </div>
            {children}
          </div>
        </div>
      </section>
      <aside className="hidden w-[40%] max-w-[560px] min-w-[420px] flex-col justify-center gap-7 border-l border-divider bg-panel p-12 lg:flex">
        <div className="font-mono text-xs tracking-wider text-brand">{eyebrow}</div>
        <h2 className="max-w-[440px] text-[34px] leading-[1.1] font-semibold tracking-tight">{headline}</h2>
        <ul className="flex max-w-[460px] flex-col gap-4">
          {benefits.map((b) => (
            <li key={b.title} className="flex gap-3">
              <span className="flex size-7 shrink-0 items-center justify-center rounded-lg border border-reviewed-border bg-accent-soft">
                <Check className="size-3.5 text-brand" aria-hidden />
              </span>
              <div className="flex flex-col">
                <span className="font-semibold">{b.title}</span>
                <span className="text-[13px] text-text-muted">{b.body}</span>
              </div>
            </li>
          ))}
        </ul>
      </aside>
    </div>
  );
}

export function Field({
  label, type = "text", value, onChange, autoComplete, hint, required = true, labelAside,
}: {
  label: string;
  type?: string;
  value: string;
  onChange: (v: string) => void;
  autoComplete?: string;
  hint?: string;
  required?: boolean;
  labelAside?: ReactNode;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between">
        <label htmlFor={id} className="text-[13px] font-medium">{label}</label>
        {labelAside}
      </div>
      <Input
        id={id} type={type} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete}
        required={required} aria-describedby={hint ? `${id}-hint` : undefined}
        className="h-11 rounded-lg border-border-strong bg-panel px-3 text-sm"
      />
      {hint && <span id={`${id}-hint`} className="text-xs text-text-subtle">{hint}</span>}
    </div>
  );
}

export function FormMessage({ kind, children }: { kind: "error" | "info"; children: ReactNode }) {
  const tone =
    kind === "error"
      ? "border-danger-border bg-danger-bg text-danger-fg"
      : "border-reviewed-border bg-accent-soft text-reviewed-fg";
  return (
    <div role={kind === "error" ? "alert" : "status"} className={`rounded-lg border px-3 py-2 text-sm ${tone}`}>
      {children}
    </div>
  );
}

export function Form({ onSubmit, children }: { onSubmit: () => void; children: ReactNode }) {
  return (
    <form
      className="flex flex-col gap-[18px]"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      {children}
    </form>
  );
}

export function PrimaryButton({ busy, busyLabel, children }: { busy: boolean; busyLabel: string; children: ReactNode }) {
  return (
    <Button type="submit" disabled={busy} className="h-[46px] w-full rounded-lg bg-brand text-sm font-semibold text-on-brand hover:bg-brand/90">
      {busy ? busyLabel : children}
    </Button>
  );
}

export function GitHubButton({ href }: { href: string }) {
  return (
    <a
      href={href}
      className="flex min-h-[46px] items-center justify-center gap-2.5 rounded-lg bg-inverse-bg text-sm font-semibold text-inverse-text hover:opacity-90"
    >
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
        <circle cx="5" cy="4" r="2" fill="none" stroke="currentColor" strokeWidth="1.6" />
        <circle cx="5" cy="14" r="2" fill="none" stroke="currentColor" strokeWidth="1.6" />
        <circle cx="13" cy="7" r="2" fill="none" stroke="currentColor" strokeWidth="1.6" />
        <path d="M5 6v6M13 9c0 2.5-3 3-8 3" fill="none" stroke="currentColor" strokeWidth="1.6" />
      </svg>
      Continue with GitHub
    </a>
  );
}

export function Divider({ children }: { children: ReactNode }) {
  return (
    <div className="flex items-center gap-3 text-xs text-text-subtle">
      <div className="h-px flex-1 bg-border" />
      {children}
      <div className="h-px flex-1 bg-border" />
    </div>
  );
}

export const authLink = "text-text-2 underline underline-offset-3 hover:text-text";

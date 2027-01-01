"use client";

import Link from "next/link";
import PublicShell from "./PublicShell";

export default function ErrorView({ reset, digest }: { reset: () => void; digest?: string }) {
  return (
    <PublicShell>
      <div className="mx-auto flex max-w-[520px] flex-col items-center gap-4 py-16 text-center">
        <p className="font-mono text-sm tracking-wide text-danger-fg">Something went wrong</p>
        <h1 className="text-[32px] font-semibold tracking-tight">This page failed to load.</h1>
        <p className="text-text-2">It is not your fault, and nothing you typed was lost on our side. Try again, or go somewhere else.</p>
        {digest && <p className="font-mono text-xs text-text-subtle">Reference: {digest}</p>}
        <div className="mt-2 flex flex-wrap justify-center gap-3 text-sm">
          <button type="button" onClick={reset} className="h-10 rounded-lg bg-brand px-4 font-semibold text-on-brand hover:bg-brand/90">Try again</button>
          <Link href="/" className="flex h-10 items-center rounded-lg border border-border-strong px-4 hover:bg-card-2">Home</Link>
          <Link href="/chat" className="flex h-10 items-center rounded-lg border border-border-strong px-4 hover:bg-card-2">Open the chat</Link>
        </div>
      </div>
    </PublicShell>
  );
}

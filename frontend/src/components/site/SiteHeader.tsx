"use client";

import Link from "next/link";
import { useAuth } from "@/components/AuthProvider";
import Logo from "@/components/chat/Logo";
import { REPO_URL } from "@/lib/site";

const LINK = "rounded-md px-1 py-2 text-sm text-text-2 hover:text-text";

export default function SiteHeader({ landing = false }: { landing?: boolean }) {
  const { user, loading } = useAuth();
  return (
    <header className="border-b border-divider">
      <div className="mx-auto flex min-h-[68px] max-w-[1200px] flex-wrap items-center gap-x-7 gap-y-2 px-4 sm:px-6">
        <Link href="/" className="flex min-h-11 items-center gap-2.5 text-text" aria-label="GroundX home">
          <Logo />
          <span className="text-[17px] font-semibold">GroundX</span>
        </Link>
        <nav aria-label="Primary" className="flex flex-wrap items-center gap-x-6">
          {landing && <a href="#how" className={LINK}>How it works</a>}
          <Link href="/library" className={LINK}>Library</Link>
          <a href={REPO_URL} className={LINK} rel="noopener noreferrer">Source code</a>
        </nav>
        <div className="ml-auto flex min-h-10 items-center gap-2.5">
          {loading ? null : user ? (
            <Link href="/chat" className="flex h-10 items-center rounded-[10px] bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand/90">
              Open app
            </Link>
          ) : (
            <>
              <Link href="/login" className="flex h-10 items-center px-3.5 text-sm text-text-2 hover:text-text">Sign in</Link>
              <Link href="/signup" className="flex h-10 items-center rounded-[10px] bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand/90">
                Get started
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}

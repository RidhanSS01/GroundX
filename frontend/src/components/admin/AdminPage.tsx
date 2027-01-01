"use client";

import Link from "next/link";
import { useAuth } from "@/components/AuthProvider";
import Logo from "@/components/chat/Logo";
import NotFoundView from "@/components/site/NotFoundView";
import { Skeleton } from "@/components/ui/skeleton";
import FeedbackPanel from "./FeedbackPanel";
import KbReportsPanel from "./KbReportsPanel";
import KpiCards from "./KpiCards";
import ProvidersPanel from "./ProvidersPanel";
import RateLimitsPanel from "./RateLimitsPanel";
import UsersPanel from "./UsersPanel";

const NAV = [["overview", "Overview"], ["providers", "Providers"], ["feedback", "Feedback"], ["kb-reports", "Library reports"], ["limits", "Rate limits"], ["users", "Users"]] as const;

export default function AdminPage() {
  const { user, loading } = useAuth();

  if (loading) {
    return <div className="p-7" role="status" aria-label="Loading"><Skeleton className="h-10 w-64 bg-card-2" /></div>;
  }
  // Anyone who is not an admin sees the same page as for an address that does not exist.
  if (!user || user.role !== "admin") return <NotFoundView />;

  return (
    <div className="min-h-dvh">
      <header className="border-b border-divider">
        <div className="flex min-h-[60px] flex-wrap items-center gap-x-6 gap-y-2 px-4 sm:px-7">
          <div className="flex items-center gap-2.5">
            <Logo size={20} />
            <span className="font-semibold">GroundX</span>
            <span className="rounded-md border border-border-strong px-1.5 py-px font-mono text-[11px] text-text-muted">admin</span>
          </div>
          <nav aria-label="Admin sections" className="flex flex-wrap gap-1 text-[13px]">
            {NAV.map(([id, label]) => (
              <a key={id} href={`#${id}`} className="rounded-lg px-2.5 py-1.5 text-text-2 hover:bg-card-2 hover:text-text">{label}</a>
            ))}
          </nav>
          <Link href="/chat" className="text-[13px] text-text-muted underline underline-offset-3 hover:text-text sm:ml-auto">Back to the app</Link>
        </div>
      </header>
      <main className="mx-auto flex max-w-[1384px] flex-col gap-6 px-4 py-6 sm:px-7">
        <h1 className="sr-only">Admin dashboard</h1>
        <KpiCards />
        <ProvidersPanel />
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
          <div className="flex min-w-0 flex-col gap-6">
            <FeedbackPanel />
            <KbReportsPanel />
          </div>
          <RateLimitsPanel />
        </div>
        <UsersPanel />
      </main>
    </div>
  );
}

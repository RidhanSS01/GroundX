import { Suspense } from "react";
import AppShell from "@/components/chat/AppShell";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  // The shell reads the URL (usePathname) at runtime, so it streams in behind a Suspense boundary.
  return (
    <Suspense fallback={<div className="h-dvh bg-bg" aria-hidden />}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}

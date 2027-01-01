import type { Metadata } from "next";
import { Suspense } from "react";
import LibraryBrowser from "@/components/library/LibraryBrowser";
import ErrorPanel from "@/components/site/ErrorPanel";
import PublicShell from "@/components/site/PublicShell";
import { Skeleton } from "@/components/ui/skeleton";
import { getKbDocs, getKbDomains } from "@/lib/kbServer";

export const metadata: Metadata = {
  title: "Library",
  description: "Browse the GroundX knowledge base: data structures, databases, caching and messaging study documents, with their review status.",
  alternates: { canonical: "/library" },
};

async function Content() {
  const [domains, docs] = await Promise.all([getKbDomains(), getKbDocs()]);
  if (!domains.ok || !docs.ok) {
    return <ErrorPanel title="The library is unavailable right now.">The documents could not be loaded. Try again in a moment.</ErrorPanel>;
  }
  return (
    <Suspense>
      <LibraryBrowser domains={domains.data} docs={docs.data} />
    </Suspense>
  );
}

export default function LibraryPage() {
  return (
    <PublicShell>
      <div className="mb-8 flex flex-col gap-2">
        <h1 className="text-[32px] font-semibold tracking-tight">Library</h1>
        <p className="max-w-[640px] text-text-2">
          The documents behind every answer. Each one shows whether a person has reviewed it; AI-drafted material is labelled until then.
        </p>
      </div>
      <Suspense fallback={<LibrarySkeleton />}>
        <Content />
      </Suspense>
    </PublicShell>
  );
}

function LibrarySkeleton() {
  return (
    <div className="flex flex-col gap-6" role="status" aria-label="Loading the library">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-32 bg-card-2" />)}
      </div>
      <Skeleton className="h-10 w-full bg-card-2" />
      <Skeleton className="h-64 w-full bg-card-2" />
    </div>
  );
}

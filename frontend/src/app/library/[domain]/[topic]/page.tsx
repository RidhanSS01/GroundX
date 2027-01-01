import type { Metadata } from "next";
import { notFound } from "next/navigation";
import Link from "next/link";
import { Suspense } from "react";
import { MessageSquare } from "lucide-react";
import SafeMarkdown from "@/components/chat/SafeMarkdown";
import ReportDialog from "@/components/library/ReportDialog";
import ReviewBadge from "@/components/library/ReviewBadge";
import ReviewToggle from "@/components/library/ReviewToggle";
import Toc from "@/components/library/Toc";
import ErrorPanel from "@/components/site/ErrorPanel";
import PublicShell from "@/components/site/PublicShell";
import { Pill } from "@/components/ui/pill";
import { Skeleton } from "@/components/ui/skeleton";
import { askAboutThisHref, excerpt, readingMinutes } from "@/lib/kb";
import { getKbDoc, getKbDomains } from "@/lib/kbServer";
import type { KbDocDetail } from "@/lib/types";

type Params = Promise<{ domain: string; topic: string }>;

async function loadDoc(domain: string, topic: string): Promise<KbDocDetail | "error"> {
  const res = await getKbDoc(domain, topic);
  if (res.ok) return res.data;
  if (res.status === 404) notFound();
  return "error";
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { domain, topic } = await params;
  const res = await getKbDoc(domain, topic);
  if (!res.ok) return { title: "Library" };
  const doc = res.data;
  const description = excerpt(doc.markdown) || `${doc.title}: a GroundX study document.`;
  return {
    title: doc.title,
    description,
    alternates: { canonical: `/library/${domain}/${topic}` },
    openGraph: { type: "article", title: doc.title, description, url: `/library/${domain}/${topic}` },
  };
}

async function DocContent({ params }: { params: Params }) {
  const { domain, topic } = await params;
  const doc = await loadDoc(domain, topic);
  if (doc === "error") return <ErrorPanel title="This document could not be loaded.">Try again in a moment.</ErrorPanel>;

  let domainName = domain;
  const domains = await getKbDomains();     // on failure the breadcrumb falls back to the id
  if (domains.ok) domainName = domains.data.find((d) => d.id === domain)?.display_name ?? domain;
  const hasH1 = doc.headings.some((h) => h.level === 1);

  return (
    <article className="flex flex-col gap-6">
      <nav aria-label="Breadcrumb" className="text-sm text-text-muted">
        <ol className="flex flex-wrap items-center gap-1.5">
          <li><Link href="/library" className="hover:text-text">Library</Link></li>
          <li aria-hidden>›</li>
          <li><Link href={`/library?domain=${domain}`} className="hover:text-text">{domainName}</Link></li>
        </ol>
      </nav>

      <header className="flex flex-col gap-4">
        {!hasH1 && <h1 className="text-[32px] font-semibold tracking-tight">{doc.title}</h1>}
        <div className="flex flex-wrap items-center gap-2">
          <ReviewBadge reviewed={doc.reviewed} lastReviewed={doc.last_reviewed} />
          {doc.level && <Pill>{doc.level}</Pill>}
          <Pill>{readingMinutes(doc.word_count)} min read</Pill>
          {doc.tags.map((t) => <Pill key={t} className="text-text-muted">{t}</Pill>)}
        </div>
        {!doc.reviewed && (
          <p className="max-w-[680px] rounded-lg border border-warning-border px-3 py-2 text-sm text-text-2">
            This document has not been reviewed by a person yet. It may contain mistakes; check important details against the references below.
          </p>
        )}
        <div className="flex flex-wrap gap-3">
          <Link href={askAboutThisHref(doc)} className="flex h-10 items-center gap-2 rounded-lg bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand/90">
            <MessageSquare className="size-4" aria-hidden /> Ask about this
          </Link>
          <ReportDialog domain={doc.domain} topic={doc.topic} title={doc.title} />
          <ReviewToggle domain={doc.domain} topic={doc.topic} reviewed={doc.reviewed} />
        </div>
      </header>

      <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_240px]">
        <div className="min-w-0 max-w-[760px] order-2 lg:order-1">
          <SafeMarkdown text={doc.markdown} headingAnchors />

          {(doc.related.length > 0 || doc.references.length > 0) && (
            <footer className="mt-12 grid gap-8 border-t border-divider pt-8 sm:grid-cols-2">
              {doc.related.length > 0 && (
                <section aria-labelledby="related">
                  <h2 id="related" className="mb-3 text-base font-semibold">Related documents</h2>
                  <ul className="flex flex-col gap-1.5 text-sm">
                    {doc.related.map((r) => (
                      <li key={`${r.domain}/${r.topic}`}>
                        <Link href={`/library/${r.domain}/${r.topic}`} className="text-brand underline underline-offset-3">{r.title}</Link>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {doc.references.length > 0 && (
                <section aria-labelledby="references">
                  <h2 id="references" className="mb-3 text-base font-semibold">References</h2>
                  <ul className="flex flex-col gap-1.5 text-sm">
                    {doc.references.map((u) => (
                      <li key={u} className="break-all">
                        <a href={u} target="_blank" rel="noopener noreferrer" className="text-brand underline underline-offset-3">{u}</a>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </footer>
          )}
        </div>
        <aside className="order-1 min-w-0 lg:order-2"><Toc headings={doc.headings} /></aside>
      </div>
    </article>
  );
}

export default function DocPage({ params }: { params: Params }) {
  return (
    <PublicShell>
      <Suspense fallback={<DocSkeleton />}>
        <DocContent params={params} />
      </Suspense>
    </PublicShell>
  );
}

function DocSkeleton() {
  return (
    <div className="flex flex-col gap-4" role="status" aria-label="Loading the document">
      <Skeleton className="h-4 w-48 bg-card-2" />
      <Skeleton className="h-10 w-2/3 bg-card-2" />
      <Skeleton className="h-72 w-full max-w-[760px] bg-card-2" />
    </div>
  );
}

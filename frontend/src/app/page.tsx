import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";
import HeroTrace from "@/components/site/HeroTrace";
import RedirectIfSignedIn from "@/components/site/RedirectIfSignedIn";
import SiteFooter from "@/components/site/SiteFooter";
import SiteHeader from "@/components/site/SiteHeader";
import StatsStrip from "@/components/site/StatsStrip";
import { loadStatsSafely, type PublicStats } from "@/lib/publicStats";
import { fetchCached } from "@/lib/serverApi";
import { SITE_DESCRIPTION } from "@/lib/site";

export const metadata: Metadata = {
  title: { absolute: "GroundX · Answers you can check" },
  description: SITE_DESCRIPTION,
  alternates: { canonical: "/" },
};

const LAYERS = [
  {
    tag: "01 · FAST PATHS", title: "Instant answers for common questions",
    body: "Exact patterns and curated question pairs answer the most-asked questions with no model call, tuned so they never answer the wrong question.",
    meta: "regex intents · semantic anchors",
  },
  {
    tag: "02 · SEARCH", title: "Hybrid search with a reranker",
    body: "Keyword and meaning search run together, a cross-encoder rereads the best candidates, and duplicates are removed before anything reaches a model.",
    meta: "BM25 + vectors · RRF · cross-encoder · MMR",
  },
  {
    tag: "03 · GENERATION", title: "Grounded, cited, resilient",
    body: "A gateway picks a model within free-tier quotas, falls back when one fails, and the answer streams back with citations to every source.",
    meta: "multi-provider gateway · SSE streaming",
  },
];

/** Cached for an hour when the API answers; a failure is a very short-lived cache entry (see fetchCached). */
async function getStats(): Promise<PublicStats | null> {
  "use cache";
  const res = await fetchCached<PublicStats>("/api/public/stats", { stale: 300, revalidate: 3600, expire: 86400 });
  return res.ok ? res.data : null;
}

const CTA = "flex min-h-12 items-center rounded-xl bg-brand px-[22px] font-semibold text-on-brand hover:bg-brand/90";

/** The stats-dependent page. While the stats resolve (or when the API is down) the same page is shown without them. */
export default function Home() {
  return (
    <Suspense fallback={<Landing stats={null} />}>
      <LandingWithStats />
    </Suspense>
  );
}

async function LandingWithStats() {
  return <Landing stats={await loadStatsSafely(getStats)} />;
}

function Landing({ stats }: { stats: PublicStats | null }) {
  return (
    <div className="text-[15px] leading-relaxed">
      <RedirectIfSignedIn />
      <SiteHeader landing />
      <main>
        <section className="mx-auto flex max-w-[1200px] flex-wrap items-center gap-14 px-4 pt-14 pb-16 sm:px-6 sm:pt-[88px] sm:pb-[72px]">
          <div className="flex min-w-0 flex-[999_1_460px] flex-col gap-6">
            <div className="font-mono text-xs tracking-wide text-brand">GROUNDED STUDY ASSISTANT · DSA + BACKEND ENGINEERING</div>
            <h1 className="text-[44px] leading-[1.02] font-semibold tracking-[-0.035em] sm:text-[64px]">
              Answers you<br />can check.
            </h1>
            <p className="max-w-[520px] text-lg text-text-2">
              GroundX answers only from a curated knowledge base, cites every source, refuses when it doesn&apos;t know, and shows you exactly how it found each answer.
            </p>
            <div className="flex flex-wrap gap-3">
              <Link href="/signup" className={CTA}>Try it free</Link>
              <a href="#how" className="flex min-h-12 items-center gap-2 rounded-xl border border-border-strong px-5 text-text hover:bg-card-2">
                See how retrieval works
                <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 7h8M7.5 3.5L11 7l-3.5 3.5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
              </a>
            </div>
            <div className="text-[13px] text-text-subtle">No card needed · guests can ask a few questions first</div>
          </div>
          <div className="min-w-0 flex-[1_1_420px]"><HeroTrace /></div>
        </section>

        {stats && <StatsStrip stats={stats.eval} />}

        <section id="how" className="mx-auto flex max-w-[1200px] scroll-mt-4 flex-col gap-10 px-4 pt-16 pb-10 sm:px-6 sm:pt-24">
          <div className="flex max-w-[640px] flex-col gap-3">
            <div className="font-mono text-xs tracking-wide text-brand">HOW AN ANSWER IS FOUND</div>
            <h2 className="text-[32px] leading-[1.1] font-semibold tracking-[-0.03em] sm:text-[40px]">The cheapest correct path, every time.</h2>
            <p className="text-text-2">Common questions are answered instantly without an AI model. Everything else goes through hybrid search and a reranker before a model writes a word.</p>
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            {LAYERS.map((l) => (
              <article key={l.tag} className="flex flex-col gap-3 rounded-[14px] border border-divider bg-panel p-[22px]">
                <span className="font-mono text-xs text-brand">{l.tag}</span>
                <h3 className="text-[19px] font-semibold">{l.title}</h3>
                <p className="text-sm text-text-2">{l.body}</p>
                <span className="mt-auto font-mono text-xs text-text-muted">{l.meta}</span>
              </article>
            ))}
          </div>
        </section>

        {stats && (
          <section aria-labelledby="study" className="mx-auto flex max-w-[1200px] flex-col gap-7 px-4 py-14 sm:px-6">
            <h2 id="study" className="text-[28px] font-semibold tracking-tight">What you can study today</h2>
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {stats.domains.map((d) => (
                <li key={d.id}>
                  <Link href={`/library?domain=${d.id}`} className="flex h-full flex-col gap-2 rounded-[14px] border border-divider bg-panel p-5 text-text hover:border-border-strong">
                    <span className="text-[17px] font-semibold">{d.display_name}</span>
                    <span className="text-[13px] text-text-2">{d.description}</span>
                    <span className="mt-1.5 font-mono text-xs text-text-muted">{d.doc_count} documents</span>
                  </Link>
                </li>
              ))}
            </ul>
            <p className="text-[13px] text-text-muted">Coming next: Python, backend frameworks, DevOps, observability and system design.</p>
          </section>
        )}

        <section className="mx-auto flex max-w-[1200px] flex-wrap gap-6 px-4 py-14 sm:px-6">
          <div className="flex min-w-[min(100%,340px)] flex-1 flex-col gap-3.5 rounded-[14px] border border-divider bg-panel p-6">
            <h2 className="text-[22px] font-semibold">Built to be trusted</h2>
            <ul className="flex list-disc flex-col gap-2 pl-[18px] text-sm text-code-text">
              <li>Every answer cites the exact section it came from</li>
              <li>AI-written study material is labelled until a human reviews it</li>
              <li>Out-of-scope questions are refused, not guessed</li>
              <li>The full retrieval trace is one click away</li>
            </ul>
          </div>
          <div className="flex min-w-[min(100%,340px)] flex-1 flex-col gap-3.5 rounded-[14px] border border-divider bg-panel p-6">
            <div className="flex items-center gap-2.5">
              <h2 className="text-[22px] font-semibold">Ask out loud</h2>
              <span className="rounded-[5px] border border-warning-border px-[7px] py-px font-mono text-[11px] text-warning">coming soon</span>
            </div>
            <p className="text-sm text-code-text">Revise hands-free: speak a question, hear a short grounded answer, see the code on screen. Interrupt any time.</p>
          </div>
        </section>

        <section className="mx-auto max-w-[1200px] px-4 pt-10 pb-24 sm:px-6">
          <div className="flex flex-wrap items-center gap-6 rounded-[18px] border border-reviewed-border bg-accent-soft p-8 sm:p-12">
            <div className="flex min-w-[min(100%,300px)] flex-[999_1_420px] flex-col gap-2">
              <h2 className="text-[26px] font-semibold tracking-tight sm:text-[32px]">Stop guessing whether the answer is right.</h2>
              <p className="text-text-2">Sign in with GitHub or email. Your history stays yours.</p>
            </div>
            <Link href="/signup" className={`${CTA} px-6`}>Create a free account</Link>
          </div>
        </section>
      </main>
      <SiteFooter />
    </div>
  );
}

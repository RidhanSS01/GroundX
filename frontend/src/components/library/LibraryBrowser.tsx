"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Input } from "@/components/ui/input";
import { Pill } from "@/components/ui/pill";
import { filterDocs, NO_FILTERS, safeDomainParam, type DocFilters } from "@/lib/kb";
import type { KbDocSummary, KbDomain } from "@/lib/types";
import ReviewBadge from "./ReviewBadge";

const SELECT = "h-10 rounded-lg border border-border-strong bg-card px-2.5 text-sm text-text";

export default function LibraryBrowser({ domains, docs }: { domains: KbDomain[]; docs: KbDocSummary[] }) {
  const params = useSearchParams();
  const initial = safeDomainParam(params.get("domain"));
  const [filters, setFilters] = useState<DocFilters>({ ...NO_FILTERS, domain: domains.some((d) => d.id === initial) ? initial : null });

  const domainName = useMemo(() => new Map(domains.map((d) => [d.id, d.display_name])), [domains]);
  const levels = useMemo(() => [...new Set(docs.map((d) => d.level).filter((l): l is string => !!l))].sort(), [docs]);
  const shown = useMemo(() => filterDocs(docs, filters), [docs, filters]);
  const patch = (p: Partial<DocFilters>) => setFilters((f) => ({ ...f, ...p }));
  const filtered = filters.query || filters.domain || filters.level || filters.review !== "all";

  return (
    <div className="flex flex-col gap-8">
      <section aria-labelledby="domains-heading" className="flex flex-col gap-4">
        <h2 id="domains-heading" className="text-lg font-semibold">Domains</h2>
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {domains.map((d) => {
            const active = filters.domain === d.id;
            return (
              <li key={d.id}>
                <button
                  type="button" aria-pressed={active} onClick={() => patch({ domain: active ? null : d.id })}
                  className={`flex h-full w-full flex-col gap-2 rounded-[14px] border p-5 text-left transition-colors hover:border-border-strong ${active ? "border-brand bg-accent-soft" : "border-divider bg-panel"}`}
                >
                  <span className="text-[17px] font-semibold">{d.display_name}</span>
                  <span className="text-[13px] text-text-2">{d.description}</span>
                  <span className="mt-auto flex flex-wrap items-center gap-2 pt-1.5 font-mono text-xs text-text-muted">
                    {d.doc_count} documents
                    <Pill tone={d.reviewed_pct > 0 ? "ok" : "warn"}>{d.reviewed_pct}% reviewed</Pill>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="docs-heading" className="flex flex-col gap-4">
        <h2 id="docs-heading" className="text-lg font-semibold">Documents</h2>
        <form role="search" aria-label="Search the library" className="flex flex-wrap items-center gap-3" onSubmit={(e) => e.preventDefault()}>
          <div className="relative min-w-[min(100%,260px)] flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-text-muted" aria-hidden />
            <label htmlFor="library-search" className="sr-only">Search documents by title or tag</label>
            <Input
              id="library-search" type="search" value={filters.query} onChange={(e) => patch({ query: e.target.value })}
              placeholder="Search titles and tags" className="h-10 pl-9" autoComplete="off"
            />
          </div>
          <label className="flex items-center gap-2 text-sm text-text-2">
            <span className="sr-only sm:not-sr-only">Domain</span>
            <select className={SELECT} value={filters.domain ?? ""} onChange={(e) => patch({ domain: e.target.value || null })}>
              <option value="">All domains</option>
              {domains.map((d) => <option key={d.id} value={d.id}>{d.display_name}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm text-text-2">
            <span className="sr-only sm:not-sr-only">Level</span>
            <select className={SELECT} value={filters.level ?? ""} onChange={(e) => patch({ level: e.target.value || null })}>
              <option value="">Any level</option>
              {levels.map((l) => <option key={l} value={l}>{l}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm text-text-2">
            <span className="sr-only sm:not-sr-only">Review</span>
            <select className={SELECT} value={filters.review} onChange={(e) => patch({ review: e.target.value as DocFilters["review"] })}>
              <option value="all">Reviewed or not</option>
              <option value="reviewed">Reviewed</option>
              <option value="unreviewed">Unreviewed</option>
            </select>
          </label>
        </form>

        <p role="status" aria-live="polite" className="text-sm text-text-muted">
          {shown.length === docs.length ? `${docs.length} documents` : `${shown.length} of ${docs.length} documents`}
        </p>

        {shown.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border-strong p-8 text-center">
            <p className="font-medium">No documents match.</p>
            <p className="mt-1 text-sm text-text-muted">Try fewer words, or clear the filters.</p>
            {filtered && (
              <button type="button" onClick={() => setFilters(NO_FILTERS)} className="mt-4 rounded-lg border border-border-strong px-3 py-2 text-sm hover:bg-card-2">
                Clear filters
              </button>
            )}
          </div>
        ) : (
          <ul className="divide-y divide-divider overflow-hidden rounded-xl border border-divider">
            {shown.map((d) => (
              <li key={d.filename}>
                <Link href={`/library/${d.domain}/${d.topic}`} className="flex flex-col gap-1.5 bg-panel px-4 py-3.5 hover:bg-card-2 sm:flex-row sm:items-center sm:gap-4">
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">{d.title}</span>
                    <span className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-text-muted">
                      <span>{domainName.get(d.domain) ?? d.domain}</span>
                      {d.level && <span>{d.level}</span>}
                      {d.tags.slice(0, 4).map((t) => <span key={t} className="font-mono">{t}</span>)}
                    </span>
                  </span>
                  <ReviewBadge reviewed={d.reviewed} lastReviewed={d.last_reviewed} />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

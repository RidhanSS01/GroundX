"use client";

import { useEffect, useRef } from "react";
import type { RetrievalInfo, Source } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Props {
  sources: Source[];
  retrieval: RetrievalInfo | null;
  /** 1-based index of the source selected by clicking a citation. */
  selected: number | null;
  /** Bumped on every citation click, so the same source can flash again. */
  selectionNonce: number;
  idPrefix?: string;
}

function Review({ reviewed }: { reviewed: boolean | undefined }) {
  if (reviewed === undefined) return null;
  return reviewed ? (
    <span className="rounded-[5px] border border-reviewed-border px-1.5 font-mono text-[11px] text-reviewed-fg">reviewed</span>
  ) : (
    <span className="rounded-[5px] border border-warning-border px-1.5 font-mono text-[11px] text-warning">unreviewed</span>
  );
}

export default function SourcesPanel({ sources, retrieval, selected, selectionNonce, idPrefix = "src" }: Props) {
  const refs = useRef<Record<number, HTMLElement | null>>({});
  const ranked = retrieval?.rerank_top_score != null;

  useEffect(() => {
    if (selected !== null) refs.current[selected]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [selected, selectionNonce]);

  const domains = retrieval?.detected_domains ? Object.entries(retrieval.detected_domains).sort((a, b) => b[1] - a[1]) : [];

  return (
    <div className="flex flex-col gap-3.5">
      <div className="flex items-baseline gap-2">
        <h2 className="text-sm font-semibold">Sources</h2>
        {sources.length > 0 && (
          <span className="font-mono text-xs text-text-muted">
            {sources.length}
            {ranked ? " · ranked by reranker" : ""}
          </span>
        )}
      </div>

      {sources.length === 0 ? (
        <p className="text-sm text-text-muted">Sources for the selected answer appear here.</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {sources.map((s, i) => {
            const n = i + 1;
            const score = s.similarity_score;
            const isSelected = selected === n;
            return (
              <li
                key={`${s.chunk_id ?? s.source_file}-${i}-${isSelected ? selectionNonce : 0}`}
                id={`${idPrefix}-${n}`}
                ref={(el) => {
                  refs.current[n] = el;
                }}
                className={cn(
                  "flex flex-col gap-1.5 rounded-lg border bg-card p-3",
                  isSelected ? "border-brand" : "border-divider",
                  isSelected && "source-flash",
                )}
                aria-current={isSelected ? "true" : undefined}
              >
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[11px] text-brand">[{n}]</span>
                  <span className="truncate font-mono text-xs" title={s.source_file}>{s.source_file}</span>
                </div>
                {s.heading_path && <div className="text-xs text-text-muted">{s.heading_path}</div>}
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded-[5px] border border-border-strong px-1.5 font-mono text-[11px] text-text-2">{s.domain || "unknown"}</span>
                  <Review reviewed={s.reviewed} />
                  {score != null && <span className="ml-auto font-mono text-[11px] text-text-2" title="rerank score">{score.toFixed(2)}</span>}
                </div>
                {ranked && score != null && (
                  <div className="h-[3px] rounded-sm bg-border" aria-hidden>
                    <div className="h-[3px] rounded-sm bg-brand" style={{ width: `${Math.max(2, Math.min(100, score * 100))}%` }} />
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}

      {domains.length > 0 && (
        <div className="mt-1 flex flex-col gap-2 border-t border-divider pt-3.5">
          <div className="text-[11px] font-medium tracking-wider text-text-subtle uppercase">Detected domains</div>
          {domains.map(([name, share]) => (
            <div key={name} className="flex items-center gap-2.5 text-xs">
              <span className="w-16 truncate uppercase">{name}</span>
              <div className="h-1.5 flex-1 rounded-[3px] bg-border" aria-hidden>
                <div className="h-1.5 rounded-[3px] bg-brand" style={{ width: `${Math.round(share * 100)}%` }} />
              </div>
              <span className="font-mono text-text-2">{Math.round(share * 100)}%</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

"use client";

import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card";
import type { Source } from "@/lib/types";

const SNIPPET_CHARS = 240;

function snippet(source: Source): string | null {
  if (!source.text) return null;
  // The chunk text starts with its "[heading path]" prefix; drop it, the path is shown separately.
  const body = source.text.replace(/^\[[^\]]*\]\s*/, "").replace(/\s+/g, " ").trim();
  return body.length > SNIPPET_CHARS ? `${body.slice(0, SNIPPET_CHARS).trimEnd()}…` : body;
}

interface Props {
  n: number;
  source: Source | undefined;
  onSelect: (n: number) => void;
}

/** A [n] citation: mono accent text; hover or focus shows the source, click selects it in the panel. */
export default function CitationLink({ n, source, onSelect }: Props) {
  const button = (
    <button
      type="button"
      onClick={() => onSelect(n)}
      aria-label={source ? `Source ${n}: ${source.source_file}` : `Source ${n}`}
      className="mx-0.5 rounded-sm font-mono text-xs text-brand align-baseline hover:underline"
    >
      [{n}]
    </button>
  );
  if (!source) return button;

  const text = snippet(source);
  return (
    <HoverCard>
      <HoverCardTrigger delay={150} closeDelay={80} render={button} />
      <HoverCardContent className="w-80 space-y-2" side="top">
        <div className="font-mono text-xs break-all text-text">{source.source_file}</div>
        {source.heading_path && <div className="text-xs text-text-muted">{source.heading_path}</div>}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="rounded-sm border border-border-strong px-1.5 font-mono text-[11px] text-text-2">
            {source.domain || "unknown"}
          </span>
          {source.reviewed === false ? (
            <span className="rounded-sm border border-warning-border px-1.5 font-mono text-[11px] text-warning">unreviewed</span>
          ) : source.reviewed ? (
            <span className="rounded-sm border border-reviewed-border px-1.5 font-mono text-[11px] text-reviewed-fg">reviewed</span>
          ) : null}
        </div>
        {text && <p className="text-xs leading-relaxed text-text-2">{text}</p>}
      </HoverCardContent>
    </HoverCard>
  );
}

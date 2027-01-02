"use client";

import { Activity, Check, Copy, FileText, RotateCcw, Zap } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { layerBadge } from "@/lib/trace";
import type { ChatMessage } from "@/lib/types";
import { useCountdown } from "@/lib/useCountdown";
import { cn } from "@/lib/utils";
import Feedback from "./Feedback";
import Logo from "./Logo";
import SafeMarkdown from "./SafeMarkdown";
import TracePanel from "./TracePanel";

interface Props {
  message: ChatMessage;
  isGuest: boolean;
  onSelectSource: (messageId: string, n: number) => void;
  onOpenSources: (messageId: string) => void;
  onRetry: (messageId: string) => void;
}

export function UserBubble({ message }: { message: ChatMessage }) {
  return (
    <div className="max-w-[80%] self-end rounded-[14px_14px_4px_14px] border border-border bg-card-2 px-3.5 py-2.5 break-words whitespace-pre-wrap">
      {message.content}
    </div>
  );
}

function RateLimitNotice({ message, isGuest, onRetry }: { message: ChatMessage; isGuest: boolean; onRetry: () => void }) {
  const left = useCountdown(message.error?.retryAfterS ?? 0);
  const daily = message.error?.scope === "daily";
  return (
    <div role="alert" className="flex flex-col gap-2 rounded-lg border border-warning-border bg-card p-3 text-sm">
      <p>{message.error?.message}</p>
      <div className="flex flex-wrap items-center gap-3">
        {!daily && (
          <span className="font-mono text-xs text-text-muted" aria-live="off">
            {left > 0 ? `You can retry in ${left}s` : "You can retry now"}
          </span>
        )}
        <Button size="sm" variant="outline" disabled={!daily && left > 0} onClick={onRetry} className="h-9">
          <RotateCcw aria-hidden /> Retry
        </Button>
        {isGuest && (
          <Link href="/signup" className="text-sm text-brand underline underline-offset-4">
            Create a free account for higher limits
          </Link>
        )}
      </div>
    </div>
  );
}

export default function MessageView({ message, isGuest, onSelectSource, onOpenSources, onRetry }: Props) {
  const [traceOpen, setTraceOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const streaming = message.status === "streaming";
  const badge = layerBadge(message.retrieval);
  const traceId = `trace-${message.id}`;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard blocked
    }
  };

  return (
    <article aria-busy={streaming} className="flex flex-col gap-3">
      <div className="flex items-center gap-2 text-xs text-text-muted">
        <Logo size={16} />
        {message.sources.length > 0 ? `GroundX · grounded in ${message.sources.length} sources` : "GroundX"}
      </div>

      {message.rewrittenQuery && (
        <div className="flex flex-wrap items-center gap-2 text-xs text-text-muted">
          <span className="rounded-md border border-border-strong px-1.5 py-px font-mono">rewritten</span>
          <span>&ldquo;{message.rewrittenQuery}&rdquo;</span>
        </div>
      )}

      {message.status === "error" && message.error ? (
        message.error.kind === "rate_limited" ? (
          <RateLimitNotice message={message} isGuest={isGuest} onRetry={() => onRetry(message.id)} />
        ) : (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-danger-border bg-danger-bg p-3 text-sm text-danger-fg">
            <span className="flex-1">{message.error.message}</span>
            <Button size="sm" variant="outline" onClick={() => onRetry(message.id)} className="h-9 bg-transparent">
              <RotateCcw aria-hidden /> Retry
            </Button>
          </div>
        )
      ) : message.refused && !streaming ? (
        <div role="status" className="rounded-lg border border-border-strong bg-card p-3.5">
          <p className="text-sm font-medium">This isn&apos;t covered by the knowledge base</p>
          <p className="mt-1 text-sm text-text-2">
            GroundX found nothing relevant enough to answer from its sources, so it declined instead of guessing.
            Try rephrasing, or choose a domain.
          </p>
        </div>
      ) : (
        <>
          {streaming && !message.content ? (
            <div className="space-y-2" aria-hidden>
              <Skeleton className="h-4 w-3/4 bg-card-2" />
              <Skeleton className="h-4 w-1/2 bg-card-2" />
            </div>
          ) : (
            <SafeMarkdown text={message.content} sources={message.sources} onSelectSource={(n) => onSelectSource(message.id, n)} />
          )}
          {streaming && message.content && <span aria-hidden className="inline-block h-4 w-1.5 animate-pulse bg-brand" />}
          {message.partial && !streaming && (
            <div role="status" className="flex flex-wrap items-center gap-3 rounded-lg border border-warning-border bg-card p-3 text-sm">
              <span className="flex-1 text-warning">Answer interrupted. What is shown is incomplete.</span>
              <Button size="sm" variant="outline" onClick={() => onRetry(message.id)} className="h-9">
                <RotateCcw aria-hidden /> Retry
              </Button>
            </div>
          )}
        </>
      )}

      {badge && !streaming && (
        <div className={cn("flex items-center gap-2 font-mono text-[11px]", badge.tone === "accent" ? "text-brand" : "text-text-muted")}>
          {badge.tone === "accent" && <Zap className="size-3" aria-hidden />}
          {badge.label}
          {message.gateway?.total_ms != null && message.retrieval?.layer === "anchor" && ` · ${Math.round(message.gateway.total_ms)} ms`}
        </div>
      )}

      {message.status === "done" && (
        <div className="flex flex-wrap items-center gap-1.5">
          {message.queryId && !message.refused && <Feedback queryId={message.queryId} />}
          {message.content && (
            <Button
              variant="ghost" size="icon" aria-label={copied ? "Copied" : "Copy answer"}
              className="size-9 rounded-md border border-border text-text-muted hover:text-text" onClick={copy}
            >
              {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
            </Button>
          )}
          {(message.retrieval || message.gateway) && (
            <Button
              variant="outline" aria-expanded={traceOpen} aria-controls={traceId} onClick={() => setTraceOpen(!traceOpen)}
              className="h-9 rounded-md border-border-strong bg-card px-3 text-[13px]"
            >
              <Activity className="text-brand" aria-hidden /> How this was answered
              <span className="font-mono text-[11px] text-text-muted">{traceOpen ? "hide" : "show"}</span>
            </Button>
          )}
          {message.sources.length > 0 && (
            <Button
              variant="outline" onClick={() => onOpenSources(message.id)}
              className="h-9 rounded-md border-border-strong bg-card px-3 text-[13px] xl:hidden"
            >
              <FileText aria-hidden /> Sources ({message.sources.length})
            </Button>
          )}
        </div>
      )}

      {traceOpen && message.status === "done" && <TracePanel id={traceId} retrieval={message.retrieval} gateway={message.gateway} voice={message.voice} />}
    </article>
  );
}

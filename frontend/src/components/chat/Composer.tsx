"use client";

import { ArrowUp, ChevronDown, Mic, Square } from "lucide-react";
import { useId, useLayoutEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { DomainInfo } from "@/lib/types";

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onStop: () => void;
  streaming: boolean;
  domains: DomainInfo[];
  selectedDomains: string[];
  onDomainsChange: (domains: string[]) => void;
  autoFocusKey?: string | null;
}

export function domainsLabel(selected: string[], all: DomainInfo[]): string {
  if (selected.length === 0 || selected.length === all.length) return "All domains";
  if (selected.length === 1) return all.find((d) => d.id === selected[0])?.display_name ?? selected[0];
  return `${selected.length} domains`;
}

/** Enter sends, Shift+Enter inserts a newline. Ignored while an IME composition is in progress. */
export function shouldSubmitOnKey(e: { key: string; shiftKey: boolean; nativeEvent?: { isComposing?: boolean } }): boolean {
  return e.key === "Enter" && !e.shiftKey && !e.nativeEvent?.isComposing;
}

export default function Composer({
  value, onChange, onSubmit, onStop, streaming, domains, selectedDomains, onDomainsChange, autoFocusKey,
}: Props) {
  const id = useId();
  const ref = useRef<HTMLTextAreaElement>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value]);

  useLayoutEffect(() => {
    ref.current?.focus();
  }, [autoFocusKey]);

  const toggle = (domainId: string, checked: boolean) =>
    onDomainsChange(checked ? [...new Set([...selectedDomains, domainId])] : selectedDomains.filter((d) => d !== domainId));

  return (
    <form
      className="flex w-full max-w-[760px] flex-col gap-2.5 rounded-[14px] border border-border-strong bg-card p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!streaming && value.trim()) onSubmit();
      }}
    >
      <label htmlFor={id} className="sr-only">Ask a question</label>
      <textarea
        id={id}
        ref={ref}
        rows={2}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (shouldSubmitOnKey(e)) {
            e.preventDefault();
            if (!streaming && value.trim()) onSubmit();
          }
        }}
        placeholder="Ask about DSA, databases, caching or messaging…"
        className="max-h-[200px] resize-none bg-transparent text-[15px] text-text outline-none placeholder:text-text-subtle"
      />
      <div className="flex flex-wrap items-center gap-2">
        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              // The name must contain the visible text (WCAG 2.5.3), so it starts with it.
              <Button type="button" variant="outline" className="h-9 gap-1.5 rounded-md border-border-strong bg-panel px-2.5 text-[13px] text-text-2" aria-label={`${domainsLabel(selectedDomains, domains)}, choose domains`} />
            }
          >
            {domainsLabel(selectedDomains, domains)}
            <ChevronDown className="size-3" aria-hidden />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-60">
            <DropdownMenuItem closeOnClick={false} onClick={() => onDomainsChange([])}>
              All domains
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            {domains.map((d) => (
              <DropdownMenuCheckboxItem
                key={d.id}
                checked={selectedDomains.includes(d.id)}
                onCheckedChange={(checked) => toggle(d.id, Boolean(checked))}
              >
                {d.display_name}
              </DropdownMenuCheckboxItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>

        <Tooltip>
          <TooltipTrigger
            render={
              <Button
                type="button" variant="outline" aria-disabled="true" aria-label="Voice mode (coming soon)"
                onClick={(e) => e.preventDefault()}
                className="ml-auto size-10 cursor-not-allowed rounded-lg border-border-strong bg-panel p-0 text-text opacity-50"
              />
            }
          >
            <Mic className="size-[18px]" aria-hidden />
          </TooltipTrigger>
          <TooltipContent>Voice mode is coming</TooltipContent>
        </Tooltip>

        {streaming ? (
          <Button type="button" onClick={onStop} aria-label="Stop generating" className="size-10 rounded-lg bg-inverse-bg p-0 text-inverse-text hover:bg-inverse-bg/90">
            <Square className="size-4 fill-current" aria-hidden />
          </Button>
        ) : (
          <Button type="submit" disabled={!value.trim()} aria-label="Send" className="size-10 rounded-lg bg-brand p-0 text-on-brand hover:bg-brand/90">
            <ArrowUp className="size-[18px]" aria-hidden />
          </Button>
        )}
      </div>
    </form>
  );
}

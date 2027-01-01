"use client";

import { useEffect, useState } from "react";
import type { KbHeading } from "@/lib/types";

/** "On this page": h2 and h3, with the section being read highlighted. */
export default function Toc({ headings }: { headings: KbHeading[] }) {
  const items = headings.filter((h) => h.level === 2 || h.level === 3);
  const [active, setActive] = useState<string | null>(null);

  useEffect(() => {
    if (!items.length || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: "-80px 0px -70% 0px" },
    );
    for (const h of items) {
      const el = document.getElementById(h.slug);
      if (el) observer.observe(el);
    }
    return () => observer.disconnect();
  }, [items]);

  if (items.length < 2) return null;
  const list = (
    <ol className="flex flex-col gap-0.5 text-[13px]">
      {items.map((h) => (
        <li key={h.slug} className={h.level === 3 ? "pl-3" : undefined}>
          <a
            href={`#${h.slug}`}
            aria-current={active === h.slug ? "location" : undefined}
            className={`block rounded-md px-2 py-1 leading-snug hover:text-text ${active === h.slug ? "bg-card-2 font-medium text-text" : "text-text-muted"}`}
          >
            {h.text}
          </a>
        </li>
      ))}
    </ol>
  );
  return (
    <>
      <nav aria-label="On this page" className="sticky top-6 hidden max-h-[calc(100dvh-3rem)] overflow-y-auto lg:block">
        <p className="mb-2 px-2 font-mono text-xs tracking-wide text-text-subtle">ON THIS PAGE</p>
        {list}
      </nav>
      <details className="mb-6 rounded-lg border border-border bg-panel lg:hidden">
        <summary className="cursor-pointer px-3 py-2.5 text-sm font-medium">On this page</summary>
        <nav aria-label="On this page (mobile)" className="px-2 pb-3">{list}</nav>
      </details>
    </>
  );
}

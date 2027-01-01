"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import rehypeSlug from "rehype-slug";
import remarkGfm from "remark-gfm";
import { citationNumber, CITATION_PREFIX, remarkCitations } from "@/lib/citations";
import type { Source } from "@/lib/types";
import CitationLink from "./CitationLink";

/**
 * Model output is untrusted. Raw HTML is never parsed (no rehype-raw), so `<img onerror=…>` shows as
 * text; only absolute http(s) links are kept (anything else becomes plain text); images are never
 * loaded (a model-chosen URL would leak the reader's IP and can be a tracking pixel).
 */
export function safeUrl(url: string): string {
  if (url.startsWith(CITATION_PREFIX)) return url;
  return /^https?:\/\/[^\s]+$/i.test(url) ? url : "";
}

interface HastNode {
  type?: string;
  value?: string;
  children?: HastNode[];
}

function hastText(node: HastNode | undefined): string {
  if (!node) return "";
  if (node.type === "text") return node.value ?? "";
  return (node.children ?? []).map(hastText).join("");
}

function CodeBlock({ node, children }: { node?: HastNode; children?: React.ReactNode }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(hastText(node).replace(/\n$/, ""));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard blocked: nothing to do
    }
  };
  return (
    <div className="group relative">
      <pre>{children}</pre>
      <button
        type="button"
        onClick={copy}
        aria-label={copied ? "Copied" : "Copy code"}
        className="absolute top-2 right-2 flex size-8 items-center justify-center rounded-md border border-border bg-card text-text-muted opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 focus-visible:opacity-100 hover:text-text"
      >
        {copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
      </button>
    </div>
  );
}

interface Props {
  text: string;
  /** Sources cited as [n]. Omit for plain documents (the library): no citation links are made. */
  sources?: Source[];
  onSelectSource?: (n: number) => void;
  /** Give h2 to h4 an id and a "#" link, so a section can be linked to. */
  headingAnchors?: boolean;
}

function Heading({ level, id, children }: { level: 2 | 3 | 4; id?: string; children?: React.ReactNode }) {
  const Tag = `h${level}` as const;
  return (
    <Tag id={id} className="group/heading scroll-mt-20">
      {children}
      {id && (
        <a href={`#${id}`} aria-label="Link to this section" className="heading-anchor ml-2 text-text-subtle no-underline opacity-0 group-hover/heading:opacity-100 focus-visible:opacity-100">
          #
        </a>
      )}
    </Tag>
  );
}

export default function SafeMarkdown({ text, sources, onSelectSource, headingAnchors = false }: Props) {
  const components: Components = {
    a({ href, children }) {
      const n = citationNumber(href);
      if (n !== null && sources) return <CitationLink n={n} source={sources[n - 1]} onSelect={onSelectSource ?? (() => {})} />;
      if (!href) return <span>{children}</span>;
      return (
        <a href={href} target="_blank" rel="noopener noreferrer">
          {children}
        </a>
      );
    },
    img({ alt }) {
      return <span className="text-text-muted">{alt ? `[image: ${alt}]` : "[image removed]"}</span>;
    },
    pre({ node, children }) {
      return <CodeBlock node={node as HastNode}>{children}</CodeBlock>;
    },
    ...(headingAnchors
      ? {
          h2: ({ id, children }) => <Heading level={2} id={id}>{children}</Heading>,
          h3: ({ id, children }) => <Heading level={3} id={id}>{children}</Heading>,
          h4: ({ id, children }) => <Heading level={4} id={id}>{children}</Heading>,
        }
      : {}),
  };

  return (
    <div className={headingAnchors ? "md md-doc" : "md"}>
      <ReactMarkdown
        remarkPlugins={sources ? [remarkGfm, [remarkCitations, { max: sources.length }]] : [remarkGfm]}
        rehypePlugins={headingAnchors ? [rehypeSlug, [rehypeHighlight, { detect: false }]] : [[rehypeHighlight, { detect: false }]]}
        urlTransform={safeUrl}
        components={components}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}

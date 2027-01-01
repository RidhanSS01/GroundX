import type { KbDocSummary } from "./types";

export interface DocFilters {
  query: string;
  domain: string | null;
  level: string | null;
  review: "all" | "reviewed" | "unreviewed";
}

export const NO_FILTERS: DocFilters = { query: "", domain: null, level: null, review: "all" };

const norm = (s: string) => s.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");

/** Client-side search over title and tags: every word typed must appear in one of them. */
export function filterDocs(docs: KbDocSummary[], f: DocFilters): KbDocSummary[] {
  const words = norm(f.query).split(/\s+/).filter(Boolean);
  return docs.filter((d) => {
    if (f.domain && d.domain !== f.domain) return false;
    if (f.level && d.level !== f.level) return false;
    if (f.review === "reviewed" && !d.reviewed) return false;
    if (f.review === "unreviewed" && d.reviewed) return false;
    if (!words.length) return true;
    const haystack = norm(`${d.title} ${d.tags.join(" ")}`);
    return words.every((w) => haystack.includes(w));
  });
}

export function readingMinutes(wordCount: number): number {
  return Math.max(1, Math.round(wordCount / 220));
}

/** Plain-text summary for meta descriptions: the first paragraph, with markdown syntax removed. */
export function excerpt(markdown: string, max = 180): string {
  const blocks = markdown.split(/\n\s*\n/);
  for (const block of blocks) {
    const t = block.trim();
    if (!t || /^(#|```|~~~|\||[-*]\s|\d+\.\s|>)/.test(t)) continue;
    const plain = t
      .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
      .replace(/[`*_~]/g, "")
      .replace(/\s+/g, " ")
      .trim();
    if (plain.length < 30) continue;
    return plain.length <= max ? plain : `${plain.slice(0, max - 1).replace(/\s+\S*$/, "")}…`;
  }
  return "";
}

/** The chat opens with this domain selected and this question typed (not sent). */
export function askAboutThisHref(doc: Pick<KbDocSummary, "domain" | "title">): string {
  const params = new URLSearchParams({ domain: doc.domain, q: `Explain ${doc.title}` });
  return `/chat?${params.toString()}`;
}

export function formatReviewDate(iso: string | null): string | null {
  if (!iso) return null;
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
}

/** Only ids that look like KB domains are accepted from the URL. */
export function safeDomainParam(value: string | null): string | null {
  return value && /^[a-z0-9][a-z0-9_-]{0,79}$/.test(value) ? value : null;
}

/** Text typed into the chat from a link: bounded, single line of plain text. */
export function safeQuestionParam(value: string | null): string {
  return (value ?? "").replace(/[\u0000-\u001f]/g, " ").trim().slice(0, 300);
}

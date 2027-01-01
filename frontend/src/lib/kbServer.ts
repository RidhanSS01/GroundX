import { cacheTag } from "next/cache";
import { fetchCached, type Fetched } from "./serverApi";
import type { KbDocDetail, KbDocSummary, KbDomain } from "./types";

// Library data is cached briefly and tagged "kb". A reviewer changing a document's review state
// (dev only) calls the refreshKb server action, which drops the tag so the change shows at once.
// Failures come back as {ok: false} with a very short cache life (see fetchCached).

const LIFE = { stale: 30, revalidate: 60, expire: 3600 };

export async function getKbDomains(): Promise<Fetched<KbDomain[]>> {
  "use cache";
  cacheTag("kb");
  const res = await fetchCached<{ domains: KbDomain[] }>("/api/kb/domains", LIFE);
  return res.ok ? { ok: true, data: res.data.domains } : res;
}

export async function getKbDocs(): Promise<Fetched<KbDocSummary[]>> {
  "use cache";
  cacheTag("kb");
  const res = await fetchCached<{ docs: KbDocSummary[] }>("/api/kb/docs", LIFE);
  return res.ok ? { ok: true, data: res.data.docs } : res;
}

export async function getKbDoc(domain: string, topic: string): Promise<Fetched<KbDocDetail>> {
  "use cache";
  cacheTag("kb", `kb:${domain}/${topic}`);
  return fetchCached<KbDocDetail>(`/api/kb/docs/${encodeURIComponent(domain)}/${encodeURIComponent(topic)}`, LIFE);
}


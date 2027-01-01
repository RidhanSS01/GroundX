import type { MetadataRoute } from "next";
import { fetchCached } from "@/lib/serverApi";
import { SITE_URL } from "@/lib/site";

interface DocList {
  docs: { domain: string; topic: string; last_reviewed: string | null }[];
}

async function getDocs(): Promise<DocList["docs"]> {
  "use cache";
  const res = await fetchCached<DocList>("/api/kb/docs", { stale: 300, revalidate: 3600, expire: 86400 });
  return res.ok ? res.data.docs : [];     // if the API is down the library pages are left out, not the whole sitemap
}

/** Public pages plus every library document. If the API is down the library pages are left out
 * rather than the whole sitemap failing. */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const pages: MetadataRoute.Sitemap = [
    { url: `${SITE_URL}/`, changeFrequency: "weekly", priority: 1 },
    { url: `${SITE_URL}/library`, changeFrequency: "weekly", priority: 0.8 },
    { url: `${SITE_URL}/login`, priority: 0.3 },
    { url: `${SITE_URL}/signup`, priority: 0.3 },
  ];
  const docs = await getDocs();
  return [
    ...pages,
    ...docs.map((d) => ({
      url: `${SITE_URL}/library/${d.domain}/${d.topic}`,
      lastModified: d.last_reviewed ?? undefined,
      changeFrequency: "monthly" as const,
      priority: 0.6,
    })),
  ];
}

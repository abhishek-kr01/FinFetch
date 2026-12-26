import { z } from "zod";
import { request } from "@/lib/api/account";
import { listing, matchesMarket } from "@/lib/api/catalog";
import type { Market } from "@/lib/market";

export type NewsView = "all" | "watchlist" | "saved";
export type NewsFilter = {
  market: Market;
  view: NewsView;
  q: string;
  company: string;
  watchlist: string;
  after: string;
  sector: string;
};
const stamp = z.iso.datetime({ offset: true });
const status = z.enum(["fresh", "stale", "unavailable", "failed"]);
const mode = z.enum(["synthetic", "real"]);
const source = z.object({
  publisher: z.string(),
  mode,
  status,
  last_success_at: stamp.nullable(),
  invalid_items: z.int().nonnegative().default(0),
});
const article = z.object({
  id: z.uuid(),
  headline: z.string().max(500),
  publisher: z.string(),
  market: z.enum(["US", "IN"]),
  mode,
  original_url: z.url().nullable(),
  category: z.string(),
  sector: z.string().nullable(),
  published_date: z.iso.date(),
  published_at: stamp.nullable(),
  retrieved_at: stamp,
  source_status: status,
  companies: z.array(listing),
  bookmarked: z.boolean(),
});
const news = z.object({
  market: z.enum(["US", "IN"]),
  items: z.array(article).max(25),
  sources: z.array(source),
  next_cursor: z.uuid().nullable(),
  sectors: z.array(z.string()),
  coverage_unavailable: z.boolean(),
});

export type NewsArticle = z.infer<typeof article>;
export type NewsPage = z.infer<typeof news>;

function allowedOriginal(item: NewsArticle) {
  if (item.mode === "synthetic") return item.original_url === null;
  if (!item.original_url) return false;
  const url = new URL(item.original_url);
  const allowed =
    item.market === "US"
      ? ["www.federalreserve.gov"]
      : ["rbi.org.in", "www.rbi.org.in"];
  return (
    url.protocol === "https:" &&
    allowed.includes(url.hostname) &&
    !url.username &&
    !url.password &&
    !url.port
  );
}

export async function readNews(
  filter: NewsFilter,
  cursor: string | null,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({
    market: filter.market,
    view: filter.view,
    limit: "15",
  });
  if (filter.q) params.set("q", filter.q);
  if (filter.company) params.set("instrument_id", filter.company);
  if (filter.watchlist && filter.view === "watchlist")
    params.set("watchlist_id", filter.watchlist);
  if (filter.after) params.set("after", filter.after);
  if (filter.sector) params.set("sector", filter.sector);
  if (cursor) params.set("cursor", cursor);
  const data = await request(`/news?${params}`, news, 200, { signal });
  const ids = data.items.map((item) => item.id);
  if (
    data.market !== filter.market ||
    new Set(ids).size !== ids.length ||
    ids.includes(cursor ?? "") ||
    (data.next_cursor !== null && data.next_cursor !== ids.at(-1)) ||
    data.items.some(
      (item) =>
        item.market !== filter.market ||
        !allowedOriginal(item) ||
        item.companies.some(
          (company) => !matchesMarket(company, filter.market),
        ) ||
        (filter.view === "saved" && !item.bookmarked),
    )
  ) {
    throw new Error("Unexpected news response.");
  }
  return data;
}

export function writeBookmark(csrf: string, id: string, saved: boolean) {
  return request(`/news/${z.uuid().parse(id)}/bookmark`, z.undefined(), 204, {
    method: saved ? "PUT" : "DELETE",
    headers: { "X-FinFetch-CSRF": csrf },
  });
}

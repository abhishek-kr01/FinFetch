import { z } from "zod";
import { request } from "@/lib/api/account";
import { listing, matchesMarket } from "@/lib/api/catalog";
import { markets, type Market } from "@/lib/market";

export type Section = "news" | "reports" | "events";
export type DisclosureFilter = {
  market: Market;
  section: Exclude<Section, "news">;
  q: string;
  company: string;
  watchlist: string;
  kind: string;
  after: string;
  through: string;
  days: string;
};
const stamp = z.iso.datetime({ offset: true });
const status = z.enum(["fresh", "stale", "unavailable", "failed"]);
const mode = z.enum(["synthetic", "real"]);
const source = z.object({
  publisher: z.string(),
  mode,
  status,
  last_success_at: stamp.nullable(),
});
const shared = {
  id: z.uuid(),
  title: z.string(),
  kind: z.string(),
  mode,
  publisher: z.string(),
  market: z.enum(["US", "IN"]),
  original_url: z.url().nullable(),
  source_status: status,
  revalidated_at: stamp,
  company: z.string().nullable(),
  listings: z.array(listing),
};
const report = z.object({
  ...shared,
  form: z.string(),
  period_end: z.iso.date().nullable(),
  filing_date: z.iso.date(),
  accepted_at: stamp.nullable(),
  amended: z.boolean(),
});
const event = z.object({
  ...shared,
  status: z.enum(["confirmed", "tentative", "changed", "cancelled"]),
  starts_on: z.iso.date(),
  ends_on: z.iso.date(),
  starts_at: stamp.nullable(),
  zone: z.enum(["America/New_York", "Asia/Kolkata"]),
  publication_date: z.iso.date().nullable(),
  revision: z.int().positive(),
});
const page = z.object({
  market: z.enum(["US", "IN"]),
  items: z.array(z.union([report, event])).max(25),
  sources: z.array(source),
  next_cursor: z.uuid().nullable(),
  coverage_unavailable: z.boolean(),
  today: z.iso.date().nullable(),
});
export type Disclosure = z.infer<typeof report> | z.infer<typeof event>;

function safeSource(item: Disclosure) {
  if (item.mode === "synthetic") return item.original_url === null;
  if (!item.original_url || item.listings.length) return false;
  const url = new URL(item.original_url);
  if (url.protocol !== "https:" || url.port || url.username || url.password)
    return false;
  if ("form" in item)
    return (
      item.market === "US" &&
      url.hostname === "www.sec.gov" &&
      /^\/Archives\/edgar\/data\/\d+\/\d{18}\/[A-Za-z0-9][A-Za-z0-9._-]*\.html?$/i.test(
        url.pathname,
      )
    );
  return item.market === "US"
    ? url.href ===
        "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
    : url.href ===
        "https://www.rbi.org.in/scripts/FS_PressRelease.aspx?prid=62422";
}

export async function readDisclosures(
  filter: DisclosureFilter,
  cursor: string | null,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({
    market: filter.market,
    limit: "15",
    days: filter.days,
  });
  for (const [name, value] of Object.entries({
    q: filter.q,
    instrument_id: filter.company,
    watchlist_id: filter.watchlist,
    kind: filter.kind,
    after: filter.after,
    through: filter.through,
    cursor,
  }))
    if (value) params.set(name, value);
  const result = await request(`/${filter.section}?${params}`, page, 200, {
    signal,
  });
  const ids = result.items.map((row) => row.id);
  if (
    result.market !== filter.market ||
    ids.length !== new Set(ids).size ||
    ids.includes(cursor ?? "") ||
    (result.next_cursor !== null && result.next_cursor !== ids.at(-1)) ||
    result.items.some(
      (row) =>
        row.market !== filter.market ||
        !safeSource(row) ||
        row.listings.some((item) => !matchesMarket(item, filter.market)) ||
        ("form" in row
          ? filter.section !== "reports" ||
            (row.period_end !== null && row.period_end > row.filing_date)
          : filter.section !== "events" ||
            row.zone !== markets[row.market].timezone ||
            row.starts_on > row.ends_on),
    )
  ) {
    throw new Error("Unexpected disclosure response.");
  }
  return result;
}

export function newsSectionHref(
  section: Section,
  market: Market,
  company = "",
  watchlist = "",
) {
  const params = new URLSearchParams({ market });
  if (section !== "news") params.set("section", section);
  if (company) params.set("company", company);
  if (watchlist) {
    params.set("view", "watchlist");
    params.set("watchlist", watchlist);
  }
  return `/news?${params}`;
}

import { z } from "zod";
import { request } from "@/lib/api/account";
import { listing, matchesMarket, type Listing } from "@/lib/api/catalog";

export const watchlistSummary = z.object({
  id: z.uuid(),
  name: z.string().min(1).max(60),
  count: z.int().min(0).max(50),
});
const reference = z.object({
  instrument_id: z.uuid(),
  sort_order: z.int().min(0).max(49),
  note: z.string().max(500),
});
const timestamp = z.iso.datetime({ offset: true });
const decimal = z.string().regex(/^-?\d+(\.\d+)?([Ee][+-]?\d+)?$/);
const source = z.object({
  feed_scope: z.literal("synthetic"),
  source_ref: z.string().startsWith("finfetch:synthetic:"),
  published_at: timestamp,
  retrieved_at: timestamp,
  revalidated_at: timestamp.nullable(),
});
const metric = z.object({
  formula: z.string(),
  unit: z.enum(["ratio", "percent"]),
  value: decimal.nullable(),
  inputs: z.array(source),
  reason: z.string().nullable(),
});
const quote = z.object({
  data_mode: z.literal("synthetic"),
  is_demo: z.literal(true),
  adjustment: z.literal("raw"),
  instrument_id: z.uuid(),
  currency: z.enum(["USD", "INR"]).nullable(),
  price: decimal.nullable(),
  availability: z.enum(["available", "unavailable"]),
  freshness: z.enum(["eod", "stale", "unavailable"]),
  as_of: timestamp.nullable(),
  trading_date: z.iso.date().nullable(),
  source: source.nullable(),
  reason: z.string().nullable(),
});
const member = reference.extend({
  listing: listing.nullable(),
  quote: quote.nullable(),
  change: metric.nullable(),
});
const watchlist = watchlistSummary.extend({
  data_mode: z.literal("synthetic"),
  is_demo: z.literal(true),
  as_of: timestamp,
  items: z.array(member).max(50),
});
const research = z.object({
  data_mode: z.literal("synthetic"),
  is_demo: z.literal(true),
  listing,
  revenue: decimal.nullable(),
  margin: metric.nullable(),
  performance: metric.nullable(),
  period_end: z.iso.date().nullable(),
  reporting_currency: z.enum(["USD", "INR"]).nullable(),
  basis: z.enum(["us_gaap", "ind_as", "ifrs"]).nullable(),
  filing_source: z.string().startsWith("finfetch:synthetic:").nullable(),
  return_start: z.iso.date().nullable(),
  return_end: z.iso.date().nullable(),
});

export type WatchlistSummary = z.infer<typeof watchlistSummary>;
export type WatchlistMember = z.infer<typeof member>;
export type MemberResearch = z.infer<typeof research>;

export function readWatchlists(signal?: AbortSignal) {
  return request("/watchlists", z.array(watchlistSummary).max(20), 200, {
    signal,
  });
}

export async function readWatchlist(id: string, signal?: AbortSignal) {
  const result = await request(
    `/watchlists/${z.uuid().parse(id)}`,
    watchlist,
    200,
    { signal },
  );
  if (
    result.id !== id ||
    result.count !== result.items.length ||
    new Set(result.items.map((item) => item.instrument_id)).size !==
      result.items.length ||
    result.items.some(
      (item, index) =>
        item.sort_order !== index ||
        (item.listing
          ? !matchesMarket(item.listing, item.listing.market) ||
            item.listing.instrument_id !== item.instrument_id
          : Boolean(item.quote || item.change)) ||
        (item.quote &&
          (item.quote.instrument_id !== item.instrument_id ||
            (item.quote.availability === "available" &&
              (!item.quote.source ||
                !item.quote.as_of ||
                !item.quote.price ||
                item.quote.currency !== item.listing?.currency ||
                item.quote.freshness === "unavailable")) ||
            (item.quote.availability === "unavailable" &&
              item.quote.price !== null))) ||
        (item.change &&
          (item.change.formula !== "price_change" ||
            item.change.unit !== "percent" ||
            (item.change.value !== null && item.change.inputs.length !== 2))),
    )
  ) {
    throw new Error("Watchlist contents did not match the requested list.");
  }
  return result;
}

export async function readMemberResearch(
  id: string,
  selected: Listing,
  signal?: AbortSignal,
) {
  const data = await request(
    `/watchlists/${z.uuid().parse(id)}/items/${selected.instrument_id}/research`,
    research,
    200,
    { signal },
  );
  if (
    !matchesMarket(data.listing, selected.market) ||
    data.listing.instrument_id !== selected.instrument_id ||
    (data.revenue !== null &&
      (!data.period_end ||
        !data.reporting_currency ||
        !data.basis ||
        !data.filing_source)) ||
    (data.margin &&
      (data.margin.formula !== "net_margin" || data.margin.unit !== "ratio")) ||
    (data.performance &&
      (data.performance.formula !== "return" ||
        data.performance.unit !== "ratio" ||
        !data.return_start ||
        !data.return_end))
  )
    throw new Error("Unexpected company research response.");
  return data;
}

function mutation<Schema extends z.ZodType>(
  path: string,
  schema: Schema,
  status: number,
  csrf: string,
  method: "POST" | "PATCH" | "DELETE",
  body?: object,
) {
  return request(path, schema, status, {
    method,
    headers: { "X-FinFetch-CSRF": csrf, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function createWatchlist(csrf: string, name: string) {
  return mutation("/watchlists", watchlistSummary, 201, csrf, "POST", { name });
}
export function renameWatchlist(csrf: string, id: string, name: string) {
  return mutation(
    `/watchlists/${z.uuid().parse(id)}`,
    watchlistSummary,
    200,
    csrf,
    "PATCH",
    { name },
  );
}
export function deleteWatchlist(csrf: string, id: string) {
  return mutation(
    `/watchlists/${z.uuid().parse(id)}`,
    z.undefined(),
    204,
    csrf,
    "DELETE",
  );
}
export function addWatchlistMember(csrf: string, id: string, row: Listing) {
  return mutation(
    `/watchlists/${z.uuid().parse(id)}/items`,
    reference,
    200,
    csrf,
    "POST",
    { market: row.market, instrument_id: row.instrument_id },
  );
}
export function updateWatchlistMember(
  csrf: string,
  id: string,
  instrument: string,
  body: { note?: string; position?: number },
) {
  return mutation(
    `/watchlists/${z.uuid().parse(id)}/items/${z.uuid().parse(instrument)}`,
    reference,
    200,
    csrf,
    "PATCH",
    body,
  );
}
export function deleteWatchlistMember(
  csrf: string,
  id: string,
  instrument: string,
) {
  return mutation(
    `/watchlists/${z.uuid().parse(id)}/items/${z.uuid().parse(instrument)}`,
    z.undefined(),
    204,
    csrf,
    "DELETE",
  );
}

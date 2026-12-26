import { z } from "zod";
import {
  catalogParams,
  isExchange,
  markets,
  type CatalogFilter,
  type Market,
} from "@/lib/market";

const demo = { data_mode: z.literal("synthetic"), is_demo: z.literal(true) };
const listingId = z.uuid();
export const listing = z.object({
  ...demo,
  instrument_id: listingId,
  issuer_id: z.uuid(),
  market: z.enum(["US", "IN"]),
  issuer_name: z.string().min(1),
  exchange_mic: z.enum(["XNYS", "XNAS", "XNSE", "XBOM"]),
  symbol: z.string().min(1),
  currency: z.enum(["USD", "INR"]),
  kind: z.literal("equity"),
  source_ref: z.string().startsWith("finfetch:synthetic:"),
});
const page = z.object({
  ...demo,
  items: z.array(listing),
  next_cursor: listingId.nullable(),
  reason: z.literal("rights_unavailable").nullable(),
});

export type Listing = z.infer<typeof listing>;

export class CatalogUnavailable extends Error {}

async function catalogRequest<Schema extends z.ZodType>(
  path: string,
  schema: Schema,
  signal: AbortSignal,
) {
  const response = await fetch(path, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(5_000)]),
    cache: "no-store",
  });
  if (response.status === 404) throw new CatalogUnavailable();
  if (!response.ok) throw new Error("Could not load company listings.");
  return schema.parse(await response.json());
}

export function matchesMarket(row: Listing, market: Market) {
  return (
    row.market === market &&
    row.currency === markets[market].currency &&
    isExchange(market, row.exchange_mic)
  );
}

export async function readCatalog(
  filter: CatalogFilter,
  limit: number,
  cursor: string | null,
  signal: AbortSignal,
) {
  const params = catalogParams(filter);
  params.set("limit", String(limit));
  if (cursor) params.set("cursor", cursor);

  const result = await catalogRequest(
    `/api/v1/instruments?${params}`,
    page,
    signal,
  );
  if (result.reason) throw new CatalogUnavailable();
  const ids = result.items.map((row) => row.instrument_id);
  if (
    result.items.length > limit ||
    new Set(ids).size !== ids.length ||
    ids.includes(cursor ?? "") ||
    (result.next_cursor !== null && result.next_cursor !== ids.at(-1)) ||
    result.items.some(
      (row) =>
        !matchesMarket(row, filter.market) ||
        (filter.exchange && row.exchange_mic !== filter.exchange),
    )
  ) {
    throw new Error("Company listings do not match the selected filters.");
  }
  return result;
}

export async function readListing(
  id: string,
  market: Market,
  signal: AbortSignal,
) {
  const row = await catalogRequest(
    `/api/v1/instruments/${listingId.parse(id)}?market=${market}`,
    listing,
    signal,
  );
  if (row.instrument_id !== id || !matchesMarket(row, market)) {
    throw new Error("Company listing does not match the selected identifier.");
  }
  return row;
}

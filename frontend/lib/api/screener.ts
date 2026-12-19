import { z } from "zod";
import { listing, matchesMarket } from "@/lib/api/catalog";
import type { ScreenSpec } from "@/lib/screener";

const amount = z
  .string()
  .regex(/^-?\d+(\.\d+)?$/)
  .nullable();
const stamp = z.iso.datetime({ offset: true });
const cursor = z.string().regex(/^[a-f0-9]{32}\.[a-f0-9]{64}$/);
const row = z
  .object({
    listing,
    revenue: amount,
    net_margin: amount,
    operating_cash_flow: amount,
    period_end: z.iso.date().nullable(),
    basis: z.enum(["us_gaap", "ind_as"]).nullable(),
    accession: z.string().nullable(),
    source: z
      .object({
        feed_scope: z.literal("synthetic"),
        source_ref: z.string().startsWith("finfetch:synthetic:"),
        published_at: stamp,
        retrieved_at: stamp,
        revalidated_at: stamp.nullable(),
      })
      .nullable(),
  })
  .refine(
    ({ period_end, source, basis }) =>
      Boolean(period_end) === Boolean(source) &&
      Boolean(source) === Boolean(basis),
  );
const result = z.object({
  data_mode: z.literal("synthetic"),
  is_demo: z.literal(true),
  market: z.enum(["US", "IN"]),
  as_of: stamp,
  items: z.array(row).max(25),
  universe_size: z.int().nonnegative(),
  matched_count: z.int().nonnegative(),
  excluded_missing: z.int().nonnegative(),
  next_cursor: cursor.nullable(),
  margin_available: z.boolean(),
  reason: z
    .enum(["rights_unavailable", "data_unavailable", "metric_unavailable"])
    .nullable(),
});

export type ScreenRow = z.infer<typeof row>;
export class ScreenerUnavailable extends Error {}

export async function readScreenResults(
  spec: ScreenSpec,
  after: string | null,
  signal: AbortSignal,
) {
  const response = await fetch("/api/v1/research/screen", {
    method: "POST",
    cache: "no-store",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...spec, cursor: after }),
    signal: AbortSignal.any([signal, AbortSignal.timeout(6000)]),
  });
  if (response.status === 404) throw new ScreenerUnavailable();
  if (!response.ok) throw new Error("Couldn’t load screen results.");
  const page = result.parse(await response.json());
  if (
    page.market !== spec.market ||
    page.items.length > page.matched_count ||
    page.matched_count + page.excluded_missing > page.universe_size ||
    (page.reason && page.items.length) ||
    new Set(page.items.map(({ listing }) => listing.instrument_id)).size !==
      page.items.length ||
    page.items.some(
      ({ listing, basis, net_margin }) =>
        !matchesMarket(listing, spec.market) ||
        (spec.exchange && listing.exchange_mic !== spec.exchange) ||
        (basis !== null &&
          basis !== (spec.market === "US" ? "us_gaap" : "ind_as")) ||
        (!page.margin_available && net_margin !== null),
    )
  ) {
    throw new Error("Screen results do not match the selected filters.");
  }
  return page;
}

import { z } from "zod";
import { readMarket, type Market } from "@/lib/market";

export const annualMetrics = [
  "revenue",
  "net_income",
  "net_margin",
  "operating_cash_flow",
] as const;
export const balanceMetrics = ["assets", "liabilities", "equity"] as const;
export const comparisonMetrics = [...annualMetrics, ...balanceMetrics] as const;
export const comparisonMetric = z.enum(comparisonMetrics);
export const selection = z.strictObject({
  market: z.enum(["US", "IN"]),
  instrument_id: z.uuid(),
});
export const comparisonSpec = z
  .strictObject({
    listings: z.array(selection).min(2).max(5),
    period: z.literal("annual"),
    metrics: z.array(comparisonMetric).min(1).max(7),
    performance: z.boolean(),
  })
  .refine(
    ({ listings, metrics }) =>
      new Set(listings.map((item) => item.instrument_id)).size ===
        listings.length && new Set(metrics).size === metrics.length,
  );
export const savedComparison = z.object({
  id: z.uuid(),
  title: z.string(),
  spec: comparisonSpec,
});
export type Selection = z.infer<typeof selection>;
export type ComparisonSpec = z.infer<typeof comparisonSpec>;
export type ComparisonMetric = z.infer<typeof comparisonMetric>;

export function comparisonHref(
  market: Market,
  selected: Selection[] = [],
  performance = false,
  metrics: ComparisonMetric[] = [...comparisonMetrics],
) {
  const params = new URLSearchParams({ market });
  if (selected.length)
    params.set(
      "listings",
      selected.map((item) => `${item.market}:${item.instrument_id}`).join(","),
    );
  if (performance) params.set("performance", "1");
  if (metrics.join(",") !== comparisonMetrics.join(","))
    params.set("metrics", metrics.join(","));
  return `/compare?${params}`;
}

export function readComparison(
  market: string | null,
  listings: string | null,
  performance: string | null,
  metrics: string | null = null,
) {
  const selected: Selection[] = [];
  if (listings && listings.length <= 220) {
    for (const entry of listings.split(",")) {
      const parts = entry.split(":");
      if (parts.length !== 2) continue;
      const value = selection.safeParse({
        market: parts[0],
        instrument_id: parts[1],
      });
      if (
        value.success &&
        selected.length < 5 &&
        !selected.some(
          (item) => item.instrument_id === value.data.instrument_id,
        )
      )
        selected.push(value.data);
    }
  }
  const parsed = z
    .array(comparisonMetric)
    .min(1)
    .max(7)
    .safeParse(metrics?.split(","));
  return {
    market: readMarket(market),
    selected,
    performance: performance === "1",
    metrics:
      parsed.success && new Set(parsed.data).size === parsed.data.length
        ? parsed.data
        : [...comparisonMetrics],
  };
}

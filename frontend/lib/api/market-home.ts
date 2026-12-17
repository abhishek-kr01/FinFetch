import { z } from "zod";

const market = z.enum(["US", "IN"]);
export type Market = z.infer<typeof market>;

export const markets = {
  US: { name: "United States", currency: "USD", timezone: "America/New_York" },
  IN: { name: "India", currency: "INR", timezone: "Asia/Kolkata" },
} as const;

const demo = {
  data_mode: z.literal("synthetic"),
  is_demo: z.literal(true),
};
const currency = z.enum(["USD", "INR"]);
const decimalPrice = z.custom<`${number}`>(
  (value) => typeof value === "string" && /^\d{1,20}(\.\d{1,8})?$/.test(value),
);

const homeMarket = z.object({
  ...demo,
  market,
  sample: z
    .object({
      listing: z.object({
        ...demo,
        instrument_id: z.uuid(),
        market,
        issuer_name: z.string().min(1),
        symbol: z.string().min(1),
        currency,
        timezone: z.string(),
      }),
      quote: z.object({
        ...demo,
        instrument_id: z.uuid(),
        currency,
        price: decimalPrice,
        availability: z.literal("available"),
        freshness: z.enum(["eod", "stale"]),
        as_of: z.iso.datetime({ offset: true }),
        source: z.object({
          feed_scope: z.literal("synthetic"),
          source_ref: z.string().startsWith("finfetch:synthetic:"),
        }),
      }),
    })
    .nullable(),
});

export type HomeSample = NonNullable<z.infer<typeof homeMarket>["sample"]>;

export async function readMarketHome(selected: Market, signal: AbortSignal) {
  const response = await fetch(`/api/v1/research/home?market=${selected}`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(5_000)]),
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("Could not load market data.");

  const payload = homeMarket.parse(await response.json());
  const sample = payload.sample;
  if (
    payload.market !== selected ||
    (sample &&
      (sample.listing.market !== selected ||
        sample.listing.instrument_id !== sample.quote.instrument_id ||
        sample.listing.currency !== markets[selected].currency ||
        sample.quote.currency !== sample.listing.currency ||
        sample.listing.timezone !== markets[selected].timezone))
  ) {
    throw new Error("Market snapshot does not match the selected market.");
  }
  return sample;
}

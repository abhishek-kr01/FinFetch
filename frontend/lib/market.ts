export type Market = "US" | "IN";

export const markets = {
  US: {
    name: "United States",
    label: "US",
    currency: "USD",
    timezone: "America/New_York",
    exchanges: ["XNYS", "XNAS"],
  },
  IN: {
    name: "India",
    label: "India",
    currency: "INR",
    timezone: "Asia/Kolkata",
    exchanges: ["XNSE", "XBOM"],
  },
} as const;

export const exchangeNames = {
  XNYS: "NYSE",
  XNAS: "Nasdaq",
  XNSE: "NSE",
  XBOM: "BSE",
} as const;

export type Exchange = keyof typeof exchangeNames;
export const searchLimit = 100;

export function readMarket(value: string | null): Market {
  return value === "IN" ? "IN" : "US";
}

export function isExchange(
  market: Market,
  value: string | null,
): value is Exchange {
  return markets[market].exchanges.some((exchange) => exchange === value);
}

export type CatalogFilter = { market: Market; q: string; exchange?: Exchange };

export function catalogParams({ market, q, exchange }: CatalogFilter) {
  const params = new URLSearchParams({ market });
  if (q) params.set("q", q);
  if (exchange) params.set("exchange", exchange);
  return params;
}

export function exploreHref(filter: CatalogFilter) {
  return `/explore?${catalogParams(filter)}`;
}

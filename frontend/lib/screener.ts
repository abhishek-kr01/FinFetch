import { z } from "zod";
import { isExchange, readMarket, type Market } from "@/lib/market";

export const screenFields = [
  "revenue",
  "net_margin",
  "operating_cash_flow",
] as const;
export const screenSort = z.enum(["company", ...screenFields, "period_end"]);
const predicate = z.strictObject({
  field: z.enum(screenFields),
  op: z.enum(["gte", "lte"]),
  value: z.string().regex(/^-?\d{1,20}(\.\d{1,12})?$/),
});
export const screenSpec = z
  .strictObject({
    market: z.enum(["US", "IN"]),
    exchange: z.enum(["XNYS", "XNAS", "XNSE", "XBOM"]).nullable(),
    filters: z.array(predicate).max(3),
    sort: z.strictObject({
      field: screenSort,
      direction: z.enum(["asc", "desc"]),
    }),
  })
  .refine(
    (spec) =>
      (spec.exchange === null || isExchange(spec.market, spec.exchange)) &&
      new Set(spec.filters.map((filter) => filter.field)).size ===
        spec.filters.length,
  );
export const savedScreen = z.object({
  id: z.uuid(),
  title: z.string(),
  spec: screenSpec,
});

export type ScreenSpec = z.infer<typeof screenSpec>;
export type Field = (typeof screenFields)[number];
export type Operator = z.infer<typeof predicate>["op"];
export type SortField = z.infer<typeof screenSort>;

export function emptyScreen(market: Market): ScreenSpec {
  return {
    market,
    exchange: null,
    filters: [],
    sort: { field: "company", direction: "asc" },
  };
}

export function readScreen(
  market: string | null,
  encoded: string | null,
): ScreenSpec {
  if (encoded && encoded.length <= 800) {
    try {
      const candidate = screenSpec.safeParse(JSON.parse(encoded));
      if (candidate.success && candidate.data.market === readMarket(market))
        return candidate.data;
    } catch {
      // Malformed links open the default screen for the selected market.
    }
  }
  return emptyScreen(readMarket(market));
}

export function screenerHref(spec: ScreenSpec) {
  const params = new URLSearchParams({ market: spec.market });
  if (JSON.stringify(spec) !== JSON.stringify(emptyScreen(spec.market))) {
    params.set("screen", JSON.stringify(spec));
  }
  return `/explore/screener?${params}`;
}

export function screenScale(field: Field, market: Market) {
  return field === "net_margin" ? -2 : market === "US" ? 6 : 7;
}

// Shift base-ten digits without converting financial inputs through binary floating point.
export function shiftDecimal(value: string, shift: number): string {
  const negative = value.startsWith("-");
  const [integer = "0", fraction = ""] = (
    negative ? value.slice(1) : value
  ).split(".");
  const point = integer.length + shift;
  const digits = integer + fraction;
  const left = (
    point > 0 ? digits.slice(0, point).padEnd(point, "0") : "0"
  ).replace(/^0+(?=\d)/, "");
  const right = (
    point < 0 ? "0".repeat(-point) + digits : digits.slice(point)
  ).replace(/0+$/, "");
  return `${negative && (left !== "0" || right) ? "-" : ""}${left}${right ? `.${right}` : ""}`;
}

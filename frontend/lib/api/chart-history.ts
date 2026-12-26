import { z } from "zod";
import type { Listing } from "@/lib/api/catalog";

const decimal = z
  .string()
  .regex(/^-?\d{1,50}(?:\.\d{1,100})?(?:[eE][+-]?\d{1,3})?$/);
const source = z.object({
  id: z.uuid(),
  dataset_id: z.uuid(),
  rights_version: z.int().positive(),
  feed_scope: z.literal("synthetic"),
  source_ref: z.string().startsWith("finfetch:synthetic:"),
  revision: z.int().positive(),
  published_at: z.iso.datetime({ offset: true }),
  retrieved_at: z.iso.datetime({ offset: true }),
  revalidated_at: z.iso.datetime({ offset: true }).nullable().optional(),
});
const studyNames = ["none", "sma", "ema", "bollinger"] as const;
const oscillatorNames = ["none", "rsi", "macd"] as const;
export type PriceStudy = (typeof studyNames)[number];
export type Oscillator = (typeof oscillatorNames)[number];
export type Basis = "raw" | "split_adjusted";
const calculation = z.object({
  formula: z.enum([
    "price_change",
    "sma",
    "ema",
    "bollinger_lower",
    "bollinger_upper",
    "rsi",
    "macd",
  ]),
  formula_version: z.literal("1.0.0"),
  unit: z.enum(["currency", "percent", "index"]),
  value: decimal.nullable(),
  reason: z.string().nullable(),
});
const point = z.object({
  trading_date: z.iso.date(),
  status: z.enum(["observed", "missing", "unknown", "closed"]),
  observation: z
    .object({
      trading_date: z.iso.date(),
      starts_at: z.iso.datetime({ offset: true }),
      ends_at: z.iso.datetime({ offset: true }),
      currency: z.string(),
      open: decimal,
      high: decimal,
      low: decimal,
      close: decimal,
      source,
    })
    .nullable(),
  volume_exact: z
    .string()
    .regex(/^\d{1,20}$/)
    .nullable(),
  studies: z.array(calculation),
  change: calculation.nullable(),
});
const history = z.object({
  data_mode: z.literal("synthetic"),
  is_demo: z.literal(true),
  instrument_id: z.uuid(),
  market: z.enum(["US", "IN"]),
  adjustment: z.enum(["raw", "split_adjusted"]),
  as_of: z.iso.datetime({ offset: true }),
  start: z.iso.date(),
  through: z.iso.date(),
  study: z.enum(studyNames),
  oscillator: z.enum(oscillatorNames),
  points: z.array(point).max(366),
  actions: z
    .array(
      z.object({
        event_id: z.string(),
        kind: z.enum(["split", "cash_dividend"]),
        trading_date: z.iso.date(),
        ex_date: z.iso.date(),
        effective_date: z.iso.date(),
        factor_or_amount: decimal,
        currency: z.string().nullable(),
        source,
      }),
    )
    .max(200),
  reason: z.string().nullable(),
  calculation_reason: z.string().nullable(),
});
export type ChartHistory = z.infer<typeof history>;
export type ChartPoint = z.infer<typeof point>;

export async function readChartHistory(
  row: Listing,
  basis: Basis,
  study: PriceStudy,
  oscillator: Oscillator,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({
    market: row.market,
    adjustment: basis,
    study,
    oscillator,
  });
  const response = await fetch(
    `/api/v1/instruments/${row.instrument_id}/chart?${params}`,
    {
      cache: "no-store",
      signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
    },
  );
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("Could not load history.");
  const data = history.parse(await response.json());
  const requested = new Set<string>(
    study === "bollinger"
      ? ["sma", "bollinger_lower", "bollinger_upper"]
      : study === "none"
        ? []
        : [study],
  );
  if (oscillator !== "none") requested.add(oscillator);
  const dayMs = 86_400_000;
  const first = Date.parse(data.start);
  if (
    data.instrument_id !== row.instrument_id ||
    data.market !== row.market ||
    data.adjustment !== basis ||
    data.study !== study ||
    data.oscillator !== oscillator ||
    (data.points.length > 0 &&
      data.points.length !== (Date.parse(data.through) - first) / dayMs + 1) ||
    data.points.some((item, i) => {
      const bar = item.observation;
      return (
        Date.parse(item.trading_date) !== first + i * dayMs ||
        (item.status === "observed") !== Boolean(bar) ||
        (data.calculation_reason !== null &&
          (item.studies.length > 0 || item.change !== null)) ||
        item.studies.some(
          (value) =>
            !requested.has(value.formula) ||
            (value.formula === "rsi"
              ? value.unit !== "index"
              : value.unit !== "currency") ||
            (value.value !== null &&
              (!Number.isFinite(Number(value.value)) ||
                (value.formula === "rsi" &&
                  (Number(value.value) < 0 || Number(value.value) > 100)))),
        ) ||
        (item.change !== null &&
          (item.change.formula !== "price_change" ||
            item.change.unit !== "percent")) ||
        (bar &&
          (bar.currency !== row.currency ||
            bar.trading_date !== item.trading_date ||
            Date.parse(bar.source.published_at) > Date.parse(data.as_of) ||
            Date.parse(bar.ends_at) > Date.parse(bar.source.published_at) ||
            Number(bar.low) > Math.min(Number(bar.open), Number(bar.close)) ||
            Number(bar.high) < Math.max(Number(bar.open), Number(bar.close)) ||
            [bar.open, bar.high, bar.low, bar.close].some(
              (value) => !Number.isFinite(Number(value)) || Number(value) <= 0,
            ))) ||
        (!bar &&
          (item.studies.length > 0 ||
            item.volume_exact !== null ||
            item.change !== null))
      );
    }) ||
    data.actions.some(
      (action) =>
        Date.parse(action.source.published_at) > Date.parse(data.as_of) ||
        (action.kind === "split"
          ? action.currency !== null ||
            action.trading_date !== action.effective_date
          : action.currency !== row.currency ||
            action.trading_date !== action.ex_date) ||
        !Number.isFinite(Number(action.factor_or_amount)) ||
        Number(action.factor_or_amount) <= 0 ||
        !data.points.some(
          (point) =>
            point.trading_date === action.trading_date &&
            (point.status === "observed" || point.status === "missing"),
        ),
    )
  )
    throw new Error("History does not match the listing, basis or calendar.");
  return data;
}

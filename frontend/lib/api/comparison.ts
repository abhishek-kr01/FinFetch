import { z } from "zod";
import { listing, matchesMarket } from "@/lib/api/catalog";
import {
  comparisonMetric,
  selection,
  type ComparisonSpec,
} from "@/lib/comparison";

const time = z.iso.datetime({ offset: true });
const date = z.iso.date();
const decimal = z.string().regex(/^-?\d+(\.\d+)?$/);
const source = z.object({
  id: z.uuid(),
  dataset_id: z.uuid(),
  rights_version: z.int().positive(),
  feed_scope: z.literal("synthetic"),
  source_ref: z.string().startsWith("finfetch:synthetic:"),
  revision: z.int().positive(),
  published_at: time,
  retrieved_at: time,
  revalidated_at: time.nullable(),
});
const filing = z.object({
  accession: z.string(),
  form: z.string(),
  period_end: date,
  published_at: time,
  retrieved_at: time,
  revision: z.int().positive(),
  source_ref: z.string().startsWith("finfetch:synthetic:"),
  amends_accession: z.string().nullable(),
  amends_revision: z.int().positive().nullable(),
});
const cell = z
  .object({
    value: decimal.nullable(),
    unit: z.enum(["currency", "ratio"]),
    currency: z.enum(["USD", "INR"]).nullable(),
    period_start: date.nullable(),
    period_end: date.nullable(),
    basis: z.enum(["us_gaap", "ind_as", "ifrs"]).nullable(),
    filing: filing.nullable(),
    sources: z.array(source).max(2),
    reason: z.string().nullable(),
  })
  .refine((item) =>
    item.value === null
      ? Boolean(item.reason)
      : Boolean(
          item.filing &&
          item.currency &&
          item.basis &&
          item.period_end &&
          item.sources.length &&
          item.reason === null,
        ),
  );
const column = z.object({
  selection,
  listing: listing.nullable(),
  cells: z.partialRecord(comparisonMetric, cell),
  shared_issuer: z.boolean(),
  reason: z.string().nullable(),
});
const performance = z.object({
  adjustment: z.literal("split_adjusted"),
  start: date.nullable(),
  through: date.nullable(),
  reason: z.string().nullable(),
  series: z
    .array(
      z.object({
        instrument_id: z.uuid(),
        currency: z.enum(["USD", "INR"]),
        points: z
          .array(z.object({ session: date, value: decimal, source }))
          .min(2)
          .max(366),
      }),
    )
    .max(5),
});
const comparison = z.object({
  data_mode: z.literal("synthetic"),
  is_demo: z.literal(true),
  as_of: time,
  columns: z.array(column).min(2).max(5),
  warnings: z.array(
    z.enum([
      "currency",
      "basis",
      "period",
      "partial",
      "shared_issuer",
      "price_currency",
    ]),
  ),
  performance: performance.nullable(),
});
export type ComparisonResult = z.infer<typeof comparison>;
export type ComparisonColumn = z.infer<typeof column>;
export type ComparisonCell = z.infer<typeof cell>;
export type Performance = z.infer<typeof performance>;
export class ComparisonUnavailable extends Error {}

export async function readComparisonResults(
  spec: ComparisonSpec,
  signal: AbortSignal,
) {
  const response = await fetch("/api/v1/research/compare", {
    method: "POST",
    cache: "no-store",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
    body: JSON.stringify(spec),
  });
  if (response.status === 404) throw new ComparisonUnavailable();
  if (!response.ok) throw new Error("Couldn’t load comparison results.");
  const result = comparison.parse(await response.json());
  if (
    result.columns.length !== spec.listings.length ||
    Boolean(result.performance) !== spec.performance ||
    result.columns.some((item, index) => {
      const wanted = spec.listings[index];
      return (
        !wanted ||
        item.selection.instrument_id !== wanted.instrument_id ||
        item.selection.market !== wanted.market ||
        (item.listing !== null &&
          (item.listing.instrument_id !== wanted.instrument_id ||
            !matchesMarket(item.listing, wanted.market) ||
            spec.metrics.some((code) => !item.cells[code]) ||
            Object.keys(item.cells).some(
              (code) =>
                !spec.metrics.includes(code as (typeof spec.metrics)[number]),
            ))) ||
        (item.listing === null && Object.keys(item.cells).length > 0) ||
        Object.values(item.cells).some(
          (value) =>
            value &&
            value.sources.some(
              (input) =>
                Date.parse(input.published_at) > Date.parse(result.as_of),
            ),
        )
      );
    })
  )
    throw new Error("Comparison results do not match the selected listings.");
  const chart = result.performance;
  if (chart && chart.series.length) {
    const dates = chart.series[0]?.points.map((point) => point.session) ?? [];
    if (
      chart.reason ||
      chart.start !== dates[0] ||
      chart.through !== dates.at(-1) ||
      chart.series.length !== spec.listings.length ||
      dates.some((day, index) => index > 0 && day <= dates[index - 1]!) ||
      chart.series.some(
        (series, index) =>
          series.instrument_id !== spec.listings[index]?.instrument_id ||
          series.currency !== result.columns[index]?.listing?.currency ||
          series.points[0]?.value !== "0" ||
          series.points.length !== dates.length ||
          series.points.some((point, index) => point.session !== dates[index]),
      )
    ) {
      throw new Error(
        "Comparison performance does not match the selected listings.",
      );
    }
  }
  return result;
}

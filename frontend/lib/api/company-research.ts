import { z } from "zod";
import type { Listing } from "@/lib/api/catalog";
import type { Cadence, StatementKind } from "@/lib/company-research";

const demo = { data_mode: z.literal("synthetic"), is_demo: z.literal(true) };
const instant = z.iso.datetime({ offset: true });
const decimal = z.custom<`${number}`>(
  (value) =>
    typeof value === "string" &&
    /^-?\d{1,50}(?:\.\d{1,100})?(?:[eE][+-]?\d{1,3})?$/.test(value),
);
const amount = z.custom<`${number}`>(
  (value) =>
    typeof value === "string" && /^-?\d{1,20}(\.\d{1,8})?$/.test(value),
);
const sourceRef = z.string().startsWith("finfetch:synthetic:");
const filing = z.object({
  accession: z.string(),
  form: z.string(),
  period_end: z.iso.date(),
  published_at: instant,
  retrieved_at: instant,
  revision: z.int().positive(),
  source_ref: sourceRef,
  amends_accession: z.string().nullable(),
  amends_revision: z.int().positive().nullable(),
});
const version = z.object({
  filing,
  period_start: z.iso.date().nullable(),
  period_end: z.iso.date(),
  fiscal_year: z.int().min(1900).max(9999),
  fiscal_quarter: z.int().min(1).max(4).nullable(),
  basis: z.enum(["us_gaap", "ind_as", "ifrs"]),
  currency: z.string().regex(/^[A-Z]{3}$/),
  rows: z.record(z.string(), amount.nullable()),
});
const statement = z.object({
  ...demo,
  issuer_id: z.uuid(),
  market: z.enum(["US", "IN"]),
  statement: z.enum(["income", "balance", "cash-flow"]),
  cadence: z.enum(["annual", "quarter"]),
  latest: version.nullable(),
  original: version.nullable(),
  reason: z.string().nullable(),
});
const metrics = z.object({
  ...demo,
  issuer_id: z.uuid(),
  market: z.enum(["US", "IN"]),
  period: version.nullable(),
  values: z
    .array(
      z.object({
        formula: z.literal("net_margin"),
        formula_version: z.string().min(1),
        unit: z.literal("ratio"),
        value: decimal.nullable(),
        reason: z.string().nullable(),
      }),
    )
    .length(1),
});
const quote = z.object({
  ...demo,
  adjustment: z.literal("raw"),
  instrument_id: z.uuid(),
  currency: z.string().nullable(),
  availability: z.enum(["available", "unavailable"]),
  freshness: z.enum(["eod", "stale", "unavailable"]),
  price: amount.nullable(),
  as_of: instant.nullable(),
  source: z
    .object({ source_ref: sourceRef, feed_scope: z.literal("synthetic") })
    .nullable(),
});

export type StatementVersion = z.infer<typeof version>;

async function read<Schema extends z.ZodType>(
  path: string,
  schema: Schema,
  signal: AbortSignal,
) {
  const response = await fetch(`/api/v1${path}`, {
    cache: "no-store",
    signal: AbortSignal.any([signal, AbortSignal.timeout(5_000)]),
  });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("Could not load research data.");
  return schema.parse(await response.json());
}

export async function readStatement(
  row: Listing,
  kind: StatementKind,
  cadence: Cadence,
  signal: AbortSignal,
) {
  const result = await read(
    `/companies/${row.issuer_id}/statements/${kind}?market=${row.market}&cadence=${cadence}`,
    statement,
    signal,
  );
  if (!result) return null;
  const { latest, original } = result;
  if (
    result.issuer_id !== row.issuer_id ||
    result.market !== row.market ||
    result.statement !== kind ||
    result.cadence !== cadence ||
    (latest && (kind === "balance") !== (latest.period_start === null)) ||
    (latest && (cadence === "quarter") !== (latest.fiscal_quarter !== null)) ||
    (original &&
      (!latest ||
        original.filing.accession !== latest.filing.amends_accession ||
        original.filing.revision !== latest.filing.amends_revision ||
        original.period_start !== latest.period_start ||
        original.period_end !== latest.period_end ||
        original.fiscal_year !== latest.fiscal_year ||
        original.fiscal_quarter !== latest.fiscal_quarter ||
        original.basis !== latest.basis ||
        original.currency !== latest.currency))
  )
    throw new Error(
      "Statement does not match the requested company and period.",
    );
  return result;
}

export async function readMargin(row: Listing, signal: AbortSignal) {
  const result = await read(
    `/companies/${row.issuer_id}/metrics?market=${row.market}`,
    metrics,
    signal,
  );
  if (!result) return null;
  const metric = result.values[0];
  if (
    result.issuer_id !== row.issuer_id ||
    result.market !== row.market ||
    !metric ||
    (metric.value !== null &&
      (!result.period?.period_start ||
        result.period.fiscal_quarter !== null ||
        result.period.rows.revenue == null ||
        result.period.rows.net_income == null))
  ) {
    throw new Error("Metric does not match the requested company and inputs.");
  }
  return { period: result.period, metric };
}

export async function readHistoricalClose(row: Listing, signal: AbortSignal) {
  const result = await read(
    `/instruments/${row.instrument_id}/quote?market=${row.market}&historical_demo=true`,
    quote,
    signal,
  );
  if (!result) return null;
  if (result.instrument_id !== row.instrument_id)
    throw new Error("Quote listing mismatch.");
  if (result.availability !== "available") return null;
  if (
    result.currency !== row.currency ||
    result.price === null ||
    !result.as_of ||
    result.freshness === "unavailable" ||
    !result.source
  ) {
    throw new Error(
      "Quote is missing verified currency, freshness or provenance.",
    );
  }
  return {
    currency: result.currency,
    price: result.price,
    asOf: result.as_of,
    freshness: result.freshness,
  };
}

import Link from "next/link";
import { companyHref, dateText } from "@/lib/company-research";
import { exchangeNames } from "@/lib/market";
import { shiftDecimal } from "@/lib/screener";
import {
  annualMetrics,
  balanceMetrics,
  type ComparisonMetric,
} from "@/lib/comparison";
import type {
  ComparisonCell,
  ComparisonColumn,
  ComparisonResult,
} from "@/lib/api/comparison";

export const metricLabels: Record<ComparisonMetric, string> = {
  revenue: "Annual revenue",
  net_income: "Net income",
  net_margin: "Net profit margin",
  operating_cash_flow: "Operating cash flow",
  assets: "Total assets",
  liabilities: "Total liabilities",
  equity: "Total equity",
};
const basisLabels = { us_gaap: "US GAAP", ind_as: "Ind AS", ifrs: "IFRS" };
const formatters = {
  USD: new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }),
  INR: new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }),
};

export function comparisonDate(value: string) {
  return dateText.format(new Date(value));
}

function period(value: ComparisonCell) {
  if (!value.period_end) return "Period unavailable";
  return value.period_start
    ? `${comparisonDate(value.period_start)} – ${comparisonDate(value.period_end)}`
    : `As of ${comparisonDate(value.period_end)}`;
}

function context(value: ComparisonCell | undefined) {
  if (!value?.period_end || !value.basis || !value.currency)
    return "Reporting context unavailable";
  return `${period(value)} · ${basisLabels[value.basis]} · Consolidated · ${value.currency} ${value.currency === "USD" ? "millions" : "crore"}`;
}

function amount(value: ComparisonCell | undefined) {
  if (!value?.value || !value.currency) return null;
  const multiplier =
    value.unit === "ratio" ? 2 : value.currency === "USD" ? -6 : -7;
  const scaled = shiftDecimal(value.value, multiplier);
  const text = formatters[value.currency].format(scaled as `${number}`);
  return value.unit === "ratio"
    ? `${text}%`
    : `${text} ${value.currency === "USD" ? "USD M" : "INR Cr"}`;
}

function unavailableReason(value: ComparisonCell | undefined) {
  if (!value) return "Listing unavailable";
  if (value.reason === "rights_unavailable") return "Permission unavailable";
  if (value.reason === "invalid_revenue_or_profit")
    return "Requires positive revenue";
  return "Source value unavailable";
}

function primaryContext(
  column: ComparisonColumn,
  rows: readonly ComparisonMetric[],
) {
  return rows
    .map((code) => column.cells[code])
    .find((cell) => cell?.period_end);
}

function FinancialTable({
  columns,
  rows,
  title,
}: {
  columns: ComparisonColumn[];
  rows: readonly ComparisonMetric[];
  title: string;
}) {
  return (
    <div
      className="panel table-scroll relative min-w-0"
      role="region"
      aria-label={title}
      tabIndex={0}
    >
      <table
        className="w-full text-sm tabular-nums text-left"
        style={{ minWidth: `${12 + columns.length * 13}rem` }}
      >
        <caption className="sr-only">{title}</caption>
        <thead className="border-b border-[var(--divider)]">
          <tr>
            <th
              scope="col"
              className="sticky left-0 z-10 min-w-32 bg-[var(--surface)] p-3"
            >
              Financial metric
            </th>
            {columns.map((column, index) => (
              <th
                scope="col"
                key={column.selection.instrument_id}
                className="min-w-44 px-3 py-4 align-top"
              >
                {column.listing ? (
                  <>
                    <Link
                      className="font-semibold text-[var(--brand)] hover:underline"
                      href={companyHref(
                        column.listing.instrument_id,
                        column.listing.market,
                        "overview",
                      )}
                    >
                      {column.listing.issuer_name}
                    </Link>
                    <p className="secondary-text mt-1 text-xs font-normal">
                      {column.listing.symbol} ·{" "}
                      {exchangeNames[column.listing.exchange_mic]} ·{" "}
                      {column.listing.currency}
                    </p>
                  </>
                ) : (
                  `Listing ${index + 1} unavailable`
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr className="border-b border-[var(--divider)]">
            <th
              scope="row"
              className="sticky left-0 z-10 bg-[var(--surface)] p-3 align-top"
            >
              Reporting period &amp; basis
            </th>
            {columns.map((column) => (
              <td
                key={column.selection.instrument_id}
                className="p-3 align-top text-xs secondary-text"
              >
                {context(primaryContext(column, rows))}
              </td>
            ))}
          </tr>
          {rows.map((code) => (
            <tr
              key={code}
              className="border-b border-[var(--divider)] last:border-0"
            >
              <th
                scope="row"
                className="sticky left-0 z-10 bg-[var(--surface)] p-3 align-top font-medium"
              >
                {metricLabels[code]}
              </th>
              {columns.map((column) => {
                const cell = column.cells[code];
                const value = amount(cell);
                const different =
                  cell?.period_end &&
                  context(cell) !== context(primaryContext(column, rows));
                return (
                  <td
                    key={column.selection.instrument_id}
                    className="p-3 align-top"
                  >
                    {value ?? (
                      <>
                        <span className="secondary-text">Unavailable</span>
                        <span className="secondary-text block text-xs">
                          {unavailableReason(cell)}
                        </span>
                      </>
                    )}
                    {different && (
                      <span className="secondary-text mt-1 block text-xs">
                        {context(cell)}
                      </span>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ComparisonTables({ result }: { result: ComparisonResult }) {
  const rows = annualMetrics.filter((code) =>
    result.columns.some((column) => code in column.cells),
  );
  const balance = balanceMetrics.filter((code) =>
    result.columns.some((column) => code in column.cells),
  );
  const warnings = result.warnings;
  const differences = [
    warnings.includes("currency") ? "reporting currencies" : null,
    warnings.includes("basis") ? "accounting standards" : null,
    warnings.includes("period") ? "fiscal periods" : null,
  ].filter(Boolean);
  return (
    <section className="space-y-4" aria-labelledby="comparison-financials">
      {differences.length > 0 && (
        <div
          role="status"
          className="rounded-lg bg-[var(--warning-bg)] p-3 text-sm text-[var(--warning)]"
        >
          <p className="font-medium">Financial reporting differs</p>
          <p className="mt-1">
            Selected companies have different {differences.join(", ")}. Original
            values are shown in their reported contexts.
          </p>
        </div>
      )}
      {warnings.includes("shared_issuer") && (
        <p className="secondary-text text-sm">
          Some listings share an issuer and its company-level financials.
        </p>
      )}
      {warnings.includes("partial") && (
        <p className="secondary-text text-sm">
          Some requested figures are unavailable. Available figures are shown
          below.
        </p>
      )}
      <h2 id="comparison-financials">Annual financial comparison</h2>
      <p className="secondary-text text-xs">
        Original reporting currencies · Annual filing data · Values rounded for
        display
      </p>
      {rows.length > 0 && (
        <FinancialTable
          columns={result.columns}
          rows={rows}
          title="Annual financial comparison"
        />
      )}
      {balance.length > 0 && (
        <details className="panel p-3">
          <summary className="control w-fit" data-variant="quiet">
            Balance sheet (as-of date)
          </summary>
          <div className="mt-3">
            <FinancialTable
              columns={result.columns}
              rows={balance}
              title="Balance sheet comparison"
            />
          </div>
        </details>
      )}
      <details className="panel p-3">
        <summary className="control w-fit" data-variant="quiet">
          Sources and revisions
        </summary>
        <div className="mt-3 space-y-4">
          {result.columns.map((column) => (
            <section key={column.selection.instrument_id} className="space-y-2">
              <h3 className="font-medium">
                {column.listing
                  ? `${column.listing.issuer_name} · ${exchangeNames[column.listing.exchange_mic]}`
                  : "Unavailable listing"}
              </h3>
              {Object.entries(column.cells).map(([code, value]) => (
                <div
                  key={code}
                  className="secondary-text text-xs wrap-anywhere"
                >
                  <p className="font-medium text-[var(--ink)]">
                    {metricLabels[code as ComparisonMetric]}
                  </p>
                  {value?.filing ? (
                    <>
                      <p>{context(value)}</p>
                      <p>
                        {value.filing.accession} · Published{" "}
                        {comparisonDate(value.filing.published_at)} ·{" "}
                        {value.filing.amends_accession
                          ? `Amends ${value.filing.amends_accession}`
                          : "Original filing"}{" "}
                        · Revision {value.filing.revision}
                      </p>
                      <p>
                        {value.sources.length
                          ? `Source: ${[...new Set(value.sources.map((source) => source.source_ref))].join(", ")}`
                          : unavailableReason(value)}
                      </p>
                      {value.sources.length > 0 && (
                        <p>
                          Exact reported{" "}
                          {code === "net_margin" ? "ratio" : "value"}:{" "}
                          {value.value ?? "Unavailable"}
                        </p>
                      )}
                    </>
                  ) : (
                    <p>{unavailableReason(value)}</p>
                  )}
                </div>
              ))}
            </section>
          ))}
        </div>
      </details>
    </section>
  );
}

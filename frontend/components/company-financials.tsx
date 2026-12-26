"use client";

import { useRef } from "react";
import Link from "next/link";
import { AskAi } from "@/components/ask-ai";
import { useQuery } from "@tanstack/react-query";
import type { Listing } from "@/lib/api/catalog";
import {
  readHistoricalClose,
  readMargin,
  readStatement,
  type StatementVersion,
} from "@/lib/api/company-research";
import {
  companyHref,
  dateText,
  millions,
  statements,
  type Cadence,
  type StatementKind,
} from "@/lib/company-research";
import { markets } from "@/lib/market";
import { PriceHistory } from "@/components/price-history";

const basisLabels = { us_gaap: "US GAAP", ind_as: "Ind AS", ifrs: "IFRS" };
const percentage = new Intl.NumberFormat("en", {
  style: "percent",
  minimumFractionDigits: 1,
  maximumFractionDigits: 2,
});

function ResearchStatus({
  message,
  retry,
}: {
  message: string;
  retry?: () => void;
}) {
  const status = useRef<HTMLParagraphElement>(null);
  return (
    <>
      <p ref={status} className="secondary-text" tabIndex={-1} role="status">
        {message}
      </p>
      {retry && (
        <button
          type="button"
          className="control"
          onClick={() => {
            status.current?.focus();
            retry();
          }}
        >
          Retry
        </button>
      )}
    </>
  );
}

function periodLabel(data: StatementVersion) {
  const end = dateText.format(new Date(data.period_end));
  if (data.period_start === null) return `As of ${end}`;
  const period = data.fiscal_quarter
    ? `Q${data.fiscal_quarter} FY${data.fiscal_year}`
    : `FY${data.fiscal_year}`;
  return `${period} · ${dateText.format(new Date(data.period_start))} to ${end}`;
}

function StatementContext({ data }: { data: StatementVersion }) {
  return (
    <div className="secondary-text space-y-1 text-sm">
      <p>{periodLabel(data)}</p>
      <p>
        Consolidated {basisLabels[data.basis]} · Reporting currency{" "}
        {data.currency} · Millions
      </p>
    </div>
  );
}

function FilingDetails({
  data: { filing },
  alternate,
}: {
  data: StatementVersion;
  alternate?: { href: string; label: string };
}) {
  return (
    <details className="shell-divider border-t pt-2">
      <summary className="min-h-11 cursor-pointer py-3 text-sm font-medium text-[var(--brand)]">
        Source and revisions
      </summary>
      <dl className="secondary-text space-y-2 pb-2 text-sm wrap-anywhere">
        <div>
          <dt className="inline font-medium">Source </dt>
          <dd className="inline">FinFetch fixture</dd>
        </div>
        <div>
          <dt className="inline font-medium">Filing </dt>
          <dd className="inline">
            {filing.accession} · Revision {filing.revision}
          </dd>
        </div>
        <div>
          <dt className="inline font-medium">Filed </dt>
          <dd className="inline">
            {dateText.format(new Date(filing.published_at))} (UTC)
          </dd>
        </div>
        <div>
          <dt className="inline font-medium">Retrieved </dt>
          <dd className="inline">
            {dateText.format(new Date(filing.retrieved_at))} (UTC)
          </dd>
        </div>
        {filing.amends_accession && (
          <div>
            <dt className="inline font-medium">Amends </dt>
            <dd className="inline">
              {filing.amends_accession} · Revision {filing.amends_revision}
            </dd>
          </div>
        )}
      </dl>
      {alternate && (
        <Link className="account-link" href={alternate.href} scroll={false}>
          {alternate.label}
        </Link>
      )}
    </details>
  );
}

function useStatement(row: Listing, kind: StatementKind, cadence: Cadence) {
  return useQuery({
    queryKey: [
      "research",
      "synthetic",
      "statement",
      row.market,
      row.issuer_id,
      kind,
      cadence,
    ],
    queryFn: ({ signal }) => readStatement(row, kind, cadence, signal),
    gcTime: 0,
  });
}

function statementMessage(reason?: string | null) {
  if (reason === "ambiguous_financial_inputs")
    return "The filings contain incompatible figures for this period.";
  if (reason === "statement_limit_exceeded")
    return "This statement exceeds the current coverage limit.";
  return "This statement is unavailable for the selected period.";
}

function formatRow(data: StatementVersion, key: string) {
  const value = data.rows[key];
  return value == null ? "Unavailable" : millions(value, data.currency);
}

export function CompanyOverview({ row }: { row: Listing }) {
  const quote = useQuery({
    queryKey: [
      "research",
      "synthetic",
      "historical-close",
      row.market,
      row.instrument_id,
    ],
    queryFn: ({ signal }) => readHistoricalClose(row, signal),
    gcTime: 0,
  });
  const financials = useStatement(row, "income", "annual");
  const close = quote.isFetching || quote.isError ? null : quote.data;
  const summary =
    financials.isFetching || financials.isError
      ? null
      : financials.data?.latest;
  const date =
    close &&
    new Intl.DateTimeFormat("en-GB", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: markets[row.market].timezone,
    }).format(new Date(close.asOf));
  return (
    <div className="max-w-3xl space-y-4">
      <PriceHistory
        key={row.instrument_id}
        row={row}
        fallback={
          close ? (
            <>
              <p className="secondary-text text-sm font-medium">
                Separate unadjusted historical quote
              </p>
              <p className="text-xl font-semibold tabular-nums">
                {new Intl.NumberFormat("en", {
                  style: "currency",
                  currency: close.currency,
                  currencyDisplay: "code",
                  maximumFractionDigits: 8,
                }).format(close.price)}
              </p>
              <p className="secondary-text text-sm">
                <span data-freshness={close.freshness}>
                  {close.freshness === "stale"
                    ? "Stale demo close"
                    : "Historical demo close"}
                </span>
                {" · "}
                <time dateTime={close.asOf}>{date}</time>{" "}
                {markets[row.market].timezone} · FinFetch fixture
              </p>
            </>
          ) : (
            <ResearchStatus
              message={
                quote.isFetching
                  ? "Loading quote…"
                  : quote.isError
                    ? "Couldn’t load the quote."
                    : "Price unavailable."
              }
              retry={
                quote.isError && !quote.isFetching
                  ? () => void quote.refetch()
                  : undefined
              }
            />
          )
        }
      />
      <section
        aria-labelledby="company-summary"
        className="panel space-y-4 p-4 sm:p-6"
      >
        <h2 id="company-summary">Annual financial summary</h2>
        {summary ? (
          <>
            <StatementContext data={summary} />
            <dl className="grid gap-4 tabular-nums sm:grid-cols-2">
              {Object.entries(statements.income.rows).map(([key, label]) => (
                <div key={key}>
                  <dt className="secondary-text text-sm">{label}</dt>
                  <dd className="text-xl font-semibold">
                    {formatRow(summary, key)}
                  </dd>
                </div>
              ))}
            </dl>
            <FilingDetails data={summary} />
            <Link
              className="control"
              data-variant="primary"
              href={companyHref(row.instrument_id, row.market, "financials")}
              scroll={false}
            >
              Open Financials
            </Link>
          </>
        ) : (
          <ResearchStatus
            message={
              financials.isFetching
                ? "Loading financials…"
                : financials.isError
                  ? "Couldn’t load financials."
                  : statementMessage(financials.data?.reason)
            }
            retry={
              financials.isError && !financials.isFetching
                ? () => void financials.refetch()
                : undefined
            }
          />
        )}
      </section>
    </div>
  );
}

export function CompanyStatements({
  row,
  kind,
  cadence,
  revision,
}: {
  row: Listing;
  kind: StatementKind;
  cadence: Cadence;
  revision: "latest" | "original";
}) {
  const query = useStatement(row, kind, cadence);
  const href = companyHref(
    row.instrument_id,
    row.market,
    "financials",
    kind,
    cadence,
  );
  const result = query.isFetching || query.isError ? null : query.data;
  const original = revision === "original";
  const selected = original ? result?.original : result?.latest;
  const alternate = result?.original
    ? {
        href: original ? href : `${href}&revision=original`,
        label: original ? "View latest filing" : "View original filing",
      }
    : undefined;
  return (
    <section
      className="panel max-w-3xl space-y-4 p-4 sm:p-6"
      aria-labelledby="company-statement"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="company-statement">Financial statements</h2>
        {selected && (
          <AskAi
            context={{
              kind: "financials",
              market: row.market,
              instrument_id: row.instrument_id,
              statement: kind,
              cadence,
              period_end: selected.period_end,
              revision,
            }}
            question={`Explain this ${statements[kind].label.toLowerCase()}.`}
            from={original ? `${href}&revision=original` : href}
          />
        )}
      </div>
      <nav aria-label="Statement type" className="flex flex-wrap gap-2">
        {(Object.keys(statements) as StatementKind[]).map((value) => (
          <Link
            className="control company-selection"
            key={value}
            scroll={false}
            aria-current={value === kind ? "page" : undefined}
            href={companyHref(
              row.instrument_id,
              row.market,
              "financials",
              value,
              cadence,
            )}
          >
            {statements[value].label}
          </Link>
        ))}
      </nav>
      <nav aria-label="Reporting period" className="flex flex-wrap gap-2">
        {(["annual", "quarter"] as const).map((value) => (
          <Link
            className="control company-selection"
            key={value}
            scroll={false}
            aria-current={value === cadence ? "page" : undefined}
            href={companyHref(
              row.instrument_id,
              row.market,
              "financials",
              kind,
              value,
            )}
          >
            {value === "annual" ? "Annual" : "Quarterly"}
          </Link>
        ))}
      </nav>
      {selected ? (
        <>
          <div role="status">
            <StatementContext data={selected} />
          </div>
          {result?.original && (
            <p className="secondary-text text-sm">
              {original ? "Original filing" : "Amended filing"}
            </p>
          )}
          <table className="data-table">
            <caption className="sr-only">
              {statements[kind].label} in {selected.currency} millions
            </caption>
            <thead>
              <tr>
                <th scope="col">Line item</th>
                <th scope="col">{selected.currency} millions</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(statements[kind].rows).map(([key, label]) => (
                <tr key={key}>
                  <th className="font-medium" scope="row">
                    {label}
                  </th>
                  <td className="wrap-anywhere">{formatRow(selected, key)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <FilingDetails data={selected} alternate={alternate} />
        </>
      ) : (
        <ResearchStatus
          message={
            query.isFetching
              ? "Loading statement…"
              : query.isError
                ? "Couldn’t load the statement."
                : original && result?.latest
                  ? "The original filing is unavailable."
                  : statementMessage(result?.reason)
          }
          retry={
            query.isError && !query.isFetching
              ? () => void query.refetch()
              : undefined
          }
        />
      )}
      {original && result?.latest && !result.original && (
        <Link className="account-link" href={href} scroll={false}>
          View latest filing
        </Link>
      )}
    </section>
  );
}

export function CompanyAnalysis({ row }: { row: Listing }) {
  const query = useQuery({
    queryKey: [
      "research",
      "synthetic",
      "net-margin",
      row.market,
      row.issuer_id,
    ],
    queryFn: ({ signal }) => readMargin(row, signal),
    gcTime: 0,
  });
  const result = query.isFetching || query.isError ? null : query.data;
  const metric = result?.metric;
  const period = result?.period;
  const reason = metric?.reason;
  const message =
    reason === "invalid_revenue_or_profit"
      ? "Unavailable. Net margin requires positive revenue."
      : reason === "ambiguous_financial_inputs"
        ? "Unavailable. The filing inputs are incompatible."
        : reason === "missing_input"
          ? "Unavailable. Revenue or net income is missing."
          : "Net margin is unavailable for this company.";
  return (
    <section
      className="panel max-w-3xl space-y-4 p-4 sm:p-6"
      aria-labelledby="company-margin"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="company-margin">Net margin</h2>
        {metric?.value != null && period && (
          <AskAi
            context={{
              kind: "metric",
              metric: "net_margin",
              market: row.market,
              instrument_id: row.instrument_id,
              period_end: period.period_end,
            }}
            question="Explain this company's net profit margin."
            from={companyHref(row.instrument_id, row.market, "analysis")}
          />
        )}
      </div>
      {period && <StatementContext data={period} />}
      {metric?.value != null && period ? (
        <p className="text-xl font-semibold tabular-nums">
          {percentage.format(metric.value)}{" "}
          <span className="secondary-text text-sm font-normal">Derived</span>
        </p>
      ) : (
        <ResearchStatus
          message={
            query.isFetching
              ? "Loading net margin…"
              : query.isError
                ? "Couldn’t load net margin."
                : message
          }
          retry={
            query.isError && !query.isFetching
              ? () => void query.refetch()
              : undefined
          }
        />
      )}
      {metric?.value != null && period && (
        <>
          <details className="shell-divider border-t pt-2">
            <summary className="min-h-11 cursor-pointer py-3 text-sm font-medium text-[var(--brand)]">
              How it’s calculated
            </summary>
            <div className="secondary-text space-y-2 text-sm">
              <p>Net income as a percentage of revenue.</p>
              <p>Net income ÷ revenue × 100</p>
              <p>
                Inputs from the same filing ({period.currency} millions). Net
                income {formatRow(period, "net_income")} · Revenue{" "}
                {formatRow(period, "revenue")}.
              </p>
              <p>Formula version {metric.formula_version}</p>
            </div>
          </details>
          <FilingDetails data={period} />
        </>
      )}
    </section>
  );
}

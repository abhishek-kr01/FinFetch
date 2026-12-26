import Link from "next/link";
import type { ScreenRow } from "@/lib/api/screener";
import { companyHref, dateText } from "@/lib/company-research";
import { exchangeNames, type Market } from "@/lib/market";
import {
  screenScale,
  shiftDecimal,
  type Field,
  type ScreenSpec,
  type SortField,
} from "@/lib/screener";

const formats = {
  US: new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 2,
    minimumFractionDigits: 2,
  }),
  IN: new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: 2,
    minimumFractionDigits: 2,
  }),
};

function metric(value: string | null, field: Field, market: Market) {
  if (value === null)
    return <span className="secondary-text">Unavailable</span>;
  const scaled = shiftDecimal(value, -screenScale(field, market));
  const text = formats[market].format(scaled as `${number}`);
  return field === "net_margin" ? `${text}%` : text;
}

export function ScreenerResults({
  rows,
  spec,
  sort,
  marginAvailable,
  cash,
  setCash,
}: {
  rows: ScreenRow[];
  spec: ScreenSpec;
  sort: (field: SortField) => void;
  marginAvailable: boolean;
  cash: boolean;
  setCash: (shown: boolean) => void;
}) {
  const unit = spec.market === "US" ? "USD M" : "INR Cr";
  const columns: { field: SortField; label: string; short?: string }[] = [
    { field: "company", label: "Company" },
    {
      field: "revenue",
      label: `Annual revenue (${unit})`,
      short: `Revenue (${unit})`,
    },
    { field: "net_margin", label: "Net profit margin", short: "Margin" },
    { field: "period_end", label: "Fiscal year-end", short: "FY end" },
    ...(cash || spec.sort.field === "operating_cash_flow"
      ? [
          {
            field: "operating_cash_flow" as const,
            label: `Operating cash flow (${unit})`,
            short: `Cash flow (${unit})`,
          },
        ]
      : []),
  ];
  return (
    <>
      <details className="w-fit max-w-full">
        <summary className="control cursor-pointer">Columns</summary>
        <label className="mt-2 flex min-h-11 items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={cash || spec.sort.field === "operating_cash_flow"}
            disabled={spec.sort.field === "operating_cash_flow"}
            onChange={(event) => setCash(event.target.checked)}
          />
          Show operating cash flow
        </label>
      </details>
      <div
        className="panel table-scroll relative min-w-0"
        role="region"
        aria-label="Screener results table"
        tabIndex={0}
      >
        <table className="w-full min-w-[40rem] text-left text-sm tabular-nums">
          <caption className="sr-only">
            Annual financial results, synthetic example data
          </caption>
          <thead className="border-b border-[var(--divider)]">
            <tr>
              {columns.map(({ field, label, short }) => (
                <th
                  key={field}
                  scope="col"
                  className="px-3"
                  aria-sort={
                    field === spec.sort.field
                      ? spec.sort.direction === "asc"
                        ? "ascending"
                        : "descending"
                      : undefined
                  }
                >
                  <button
                    type="button"
                    className="control whitespace-nowrap"
                    data-variant="quiet"
                    disabled={field === "net_margin" && !marginAvailable}
                    onClick={() => sort(field)}
                  >
                    <span className="sr-only">Sort by </span>
                    {short ? (
                      <>
                        <span className="sm:hidden">{short}</span>
                        <span className="hidden sm:inline">{label}</span>
                      </>
                    ) : (
                      label
                    )}
                    {field === spec.sort.field && (
                      <span aria-hidden="true">
                        {spec.sort.direction === "asc" ? "↑" : "↓"}
                      </span>
                    )}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const listing = row.listing;
              return (
                <tr
                  key={listing.instrument_id}
                  className="border-b border-[var(--divider)] last:border-0"
                >
                  <th
                    scope="row"
                    className="min-w-44 px-4 py-3 align-top font-normal"
                  >
                    <Link
                      className="font-semibold text-[var(--brand)] underline-offset-4 hover:underline"
                      href={companyHref(
                        listing.instrument_id,
                        listing.market,
                        "overview",
                      )}
                    >
                      {listing.issuer_name}
                      <span className="secondary-text mt-1 block text-xs font-normal">
                        {listing.symbol} · {exchangeNames[listing.exchange_mic]}
                      </span>
                    </Link>
                    {row.source && (
                      <details className="secondary-text mt-1 text-xs">
                        <summary className="min-h-8 cursor-pointer py-2">
                          Filing details
                          <span className="sr-only">
                            {" "}
                            for {listing.issuer_name}
                          </span>
                        </summary>
                        <p>
                          {row.basis === "us_gaap"
                            ? "Consolidated US GAAP"
                            : "Consolidated Ind AS"}{" "}
                          · {listing.currency}
                        </p>
                        <p>
                          Published{" "}
                          {dateText.format(new Date(row.source.published_at))}
                        </p>
                        <p>FinFetch synthetic fixture · {row.accession}</p>
                      </details>
                    )}
                  </th>
                  <td className="px-4 py-3 align-top">
                    {metric(row.revenue, "revenue", spec.market)}
                  </td>
                  <td className="px-4 py-3 align-top">
                    {metric(row.net_margin, "net_margin", spec.market)}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 align-top">
                    {row.period_end ? (
                      dateText.format(new Date(row.period_end))
                    ) : (
                      <span className="secondary-text">Unavailable</span>
                    )}
                  </td>
                  {(cash || spec.sort.field === "operating_cash_flow") && (
                    <td className="px-4 py-3 align-top">
                      {metric(
                        row.operating_cash_flow,
                        "operating_cash_flow",
                        spec.market,
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

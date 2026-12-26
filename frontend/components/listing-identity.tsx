"use client";

import { useEffect, useRef } from "react";
import Link from "next/link";
import { AskAi } from "@/components/ask-ai";
import { useQuery } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import { AppShell } from "@/components/app-shell";
import {
  CompanyOverview,
  CompanyStatements,
  CompanyAnalysis,
} from "@/components/company-financials";
import { CatalogUnavailable, readListing } from "@/lib/api/catalog";
import { exchangeNames, exploreHref, markets, type Market } from "@/lib/market";
import { rememberListing } from "@/lib/recent-listings";
import { comparisonHref } from "@/lib/comparison";
import { AddToWatchlist } from "@/components/watchlist-actions";
import { AlertEntry } from "@/components/alert-controls";
import {
  companyHref,
  sections,
  type Cadence,
  type CompanySection,
  type StatementKind,
} from "@/lib/company-research";

const sectionLabels = {
  overview: "Overview",
  financials: "Financials",
  analysis: "Analysis",
};

export function ListingIdentity({
  id,
  market,
  section,
  statement,
  cadence,
  revision,
}: {
  id: string;
  market: Market;
  section: CompanySection;
  statement: StatementKind;
  cadence: Cadence;
  revision: "original" | "latest";
}) {
  const account = useAccount()?.data;
  const scope = account ? (account.session_scope ?? "guest") : null;
  const status = useRef<HTMLParagraphElement>(null);
  const query = useQuery({
    queryKey: ["catalog", "synthetic", "listing", market, id],
    queryFn: ({ signal }) => readListing(id, market, signal),
    gcTime: 0,
  });
  const row = query.isSuccess && !query.isFetching ? query.data : null;

  useEffect(() => {
    if (row && scope) rememberListing(market, scope, row.instrument_id);
  }, [market, row, scope]);

  const unavailable = query.error instanceof CatalogUnavailable;
  return (
    <AppShell
      title="Explore"
      heading={row?.issuer_name ?? "Company listing"}
      current="explore"
      searchMarket={market}
    >
      <Link className="account-link" href={exploreHref({ market, q: "" })}>
        Back to Explore
      </Link>
      {row ? (
        <>
          <section
            className="max-w-3xl space-y-2"
            aria-label="Listing identity"
          >
            <p className="font-semibold wrap-anywhere">{row.symbol}</p>
            <p className="secondary-text text-sm">
              {exchangeNames[row.exchange_mic]} · {markets[market].label} ·{" "}
              Listing currency {row.currency} · Equity
            </p>
            <p className="secondary-text text-sm">
              Synthetic example · FinFetch fixtures
            </p>
            {section === "overview" && (
              <div className="flex flex-wrap gap-2">
                <Link
                  className="control"
                  href={comparisonHref(market, [
                    { market, instrument_id: row.instrument_id },
                  ])}
                >
                  Compare
                </Link>
                <AddToWatchlist listing={row} />
                <AskAi
                  context={{
                    kind: "company",
                    market,
                    instrument_id: row.instrument_id,
                  }}
                  question="Explain this company's financial overview."
                  from={companyHref(id, market, "overview")}
                />
                <AlertEntry listing={row} />
                <Link
                  className="control"
                  href={`/news?market=${market}&company=${row.instrument_id}`}
                >
                  Company news
                </Link>
              </div>
            )}
          </section>
          <nav aria-label="Company sections" className="flex flex-wrap gap-2">
            {sections.map((item) => (
              <Link
                className="control company-selection"
                key={item}
                aria-current={section === item ? "page" : undefined}
                href={companyHref(id, market, item)}
                scroll={false}
              >
                {sectionLabels[item]}
              </Link>
            ))}
          </nav>
          {section === "overview" && <CompanyOverview row={row} />}
          {section === "financials" && (
            <CompanyStatements
              row={row}
              kind={statement}
              cadence={cadence}
              revision={revision}
            />
          )}
          {section === "analysis" && <CompanyAnalysis row={row} />}
        </>
      ) : (
        <>
          <p
            ref={status}
            tabIndex={-1}
            className="secondary-text"
            role="status"
          >
            {unavailable
              ? "This listing is unavailable for the selected market."
              : query.isError
                ? "Couldn’t load this listing."
                : "Loading listing…"}
          </p>
          {query.isError && !unavailable && (
            <button
              type="button"
              className="control"
              onClick={() => {
                status.current?.focus();
                void query.refetch();
              }}
            >
              Retry
            </button>
          )}
        </>
      )}
    </AppShell>
  );
}

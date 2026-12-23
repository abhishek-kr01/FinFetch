"use client";

import { useState } from "react";
import Link from "next/link";
import { useQueries, useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { AskAi } from "@/components/ask-ai";
import { ComparisonPicker } from "@/components/comparison-picker";
import { ComparisonTables } from "@/components/comparison-table";
import { ComparisonPerformance } from "@/components/comparison-performance";
import { ResearchSave } from "@/components/screener-save";
import { useAccount } from "@/components/account/provider";
import { readSavedComparisons } from "@/lib/api/account";
import { readListing, type Listing } from "@/lib/api/catalog";
import {
  ComparisonUnavailable,
  readComparisonResults,
} from "@/lib/api/comparison";
import {
  comparisonHref,
  type ComparisonSpec,
  type Selection,
} from "@/lib/comparison";
import { companyHref } from "@/lib/company-research";
import { exchangeNames, exploreHref, markets, type Market } from "@/lib/market";

export function Comparison({
  initial,
}: {
  initial: {
    market: Market;
    selected: Selection[];
    performance: boolean;
    metrics: ComparisonSpec["metrics"];
  };
}) {
  const account = useAccount(true);
  const [selected, setSelected] = useState(initial.selected);
  const [metrics, setMetrics] = useState<ComparisonSpec["metrics"]>(
    initial.metrics,
  );
  const [performance, setPerformance] = useState(initial.performance);
  const selectionQueries = useQueries({
    queries: selected.map(({ instrument_id, market }) => ({
      queryKey: ["catalog", "synthetic", "listing", market, instrument_id],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        readListing(instrument_id, market, signal),
      gcTime: 0,
    })),
  });
  const spec: ComparisonSpec = {
    listings: selected,
    period: "annual",
    metrics,
    performance,
  };
  const query = useQuery({
    queryKey: ["comparison", spec],
    queryFn: ({ signal }) => readComparisonResults(spec, signal),
    enabled: selected.length >= 2,
    gcTime: 0,
  });
  const loading = selected.length >= 2 && (query.isPending || query.isFetching);
  const result = !loading && query.isSuccess ? query.data : null;
  const market = initial.market;

  function update(
    listings: Selection[],
    chart = performance,
    visibleMetrics = metrics,
  ) {
    setSelected(listings);
    setPerformance(chart);
    setMetrics(visibleMetrics);
    window.history.replaceState(
      null,
      "",
      comparisonHref(market, listings, chart, visibleMetrics),
    );
  }
  function choose(listing: Listing, replace?: number) {
    if (selected.some((item) => item.instrument_id === listing.instrument_id))
      return;
    const next = [...selected];
    const selection = {
      instrument_id: listing.instrument_id,
      market: listing.market,
    };
    if (replace === undefined) {
      if (next.length === 5) return;
      next.push(selection);
    } else next[replace] = selection;
    update(next);
  }
  const identities = selected.map((item, index) => {
    if (result) return result.columns[index]?.listing ?? null;
    const lookup = selectionQueries[index];
    return lookup?.isSuccess &&
      !lookup.isFetching &&
      lookup.data.instrument_id === item.instrument_id
      ? lookup.data
      : null;
  });
  const status =
    selected.length < 2
      ? "Select at least two companies to compare."
      : loading
        ? "Loading annual financial comparison…"
        : query.error instanceof ComparisonUnavailable
          ? "Comparison data is unavailable."
          : query.isError
            ? "Couldn’t load comparison."
            : result?.columns.every((column) => !column.listing)
              ? "Selected listings are unavailable."
              : "Comparison updated.";
  return (
    <AppShell
      title="Explore"
      heading="Compare companies"
      current="explore"
      searchMarket={market}
      destination={comparisonHref(market, selected, performance, metrics)}
    >
      <div className="max-w-6xl min-w-0 space-y-5">
        <Link className="account-link" href={exploreHref({ market, q: "" })}>
          Back to Explore
        </Link>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <p className="secondary-text text-sm">
              Compare 2–5 companies side by side in their reported currencies
              and fiscal periods.
            </p>
            <p className="secondary-text text-sm">Synthetic example data</p>
            {result &&
              result.columns.length >= 2 &&
              result.columns.every((column) => column.listing) && (
                <AskAi
                  context={{ kind: "comparison", spec }}
                  question="Explain the comparable annual metrics for these companies."
                  from={comparisonHref(market, selected, performance, metrics)}
                />
              )}
          </div>
          <ResearchSave
            key={account.data?.session_scope ?? "guest"}
            spec={spec}
            summary={
              identities
                .map((listing, index) =>
                  listing
                    ? `${listing.symbol} (${exchangeNames[listing.exchange_mic]})`
                    : `Listing ${index + 1}`,
                )
                .join(" · ") || "Select companies to compare"
            }
            kind="comparison"
            canSave={Boolean(
              result &&
              result.columns.length >= 2 &&
              result.columns.every((column) => column.listing),
            )}
            href={comparisonHref(market, selected, performance, metrics)}
            load={readSavedComparisons}
            persist={(title, value) =>
              account.mutate("/research/saved-comparisons", {
                title,
                spec: value,
              })
            }
            apply={(value) =>
              update(value.listings, value.performance, value.metrics)
            }
            describe={(value) => `${value.listings.length} listings`}
          />
        </div>
        <section aria-label="Selected companies" className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {selected.map((item, index) => {
              const listing = identities[index];
              return (
                <article key={index} className="panel min-w-0 space-y-2 p-3">
                  <p className="secondary-text text-xs">
                    Listing {index + 1} · {markets[item.market].name}
                  </p>
                  {listing ? (
                    <>
                      <Link
                        className="font-semibold text-[var(--brand)] wrap-anywhere hover:underline"
                        href={companyHref(
                          listing.instrument_id,
                          listing.market,
                          "overview",
                        )}
                      >
                        {listing.issuer_name}
                      </Link>
                      <p className="secondary-text text-sm">
                        {listing.symbol} · {exchangeNames[listing.exchange_mic]}{" "}
                        · {listing.currency}
                      </p>
                    </>
                  ) : (
                    <p role="status" className="secondary-text text-sm">
                      {selectionQueries[index]?.isPending || loading
                        ? "Loading listing…"
                        : "Listing unavailable."}
                    </p>
                  )}
                  <div className="flex flex-wrap gap-2">
                    <ComparisonPicker
                      selected={selected}
                      replace={index}
                      market={item.market}
                      choose={choose}
                    />
                    <button
                      className="control"
                      type="button"
                      aria-label={`Remove listing ${index + 1}`}
                      onClick={() => {
                        update(
                          selected.filter((_, position) => position !== index),
                        );
                        document.getElementById("comparison-count")?.focus();
                      }}
                    >
                      Remove
                    </button>
                  </div>
                </article>
              );
            })}
            {selected.length < 2 && (
              <div className="panel flex min-h-24 items-center justify-center p-3">
                <p className="secondary-text text-sm">
                  {selected.length
                    ? "Add one more company"
                    : "Select your first company"}
                </p>
              </div>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <ComparisonPicker
              selected={selected}
              market={market}
              choose={choose}
            />
            <p
              role="status"
              id="comparison-count"
              tabIndex={-1}
              className="secondary-text text-sm"
            >
              {selected.length} of 5 listings selected
            </p>
          </div>
        </section>
        <div aria-live="polite" className="secondary-text text-sm">
          {status}
        </div>
        {query.isError && !(query.error instanceof ComparisonUnavailable) && (
          <button
            className="control"
            type="button"
            onClick={() => void query.refetch()}
          >
            Retry
          </button>
        )}
        {result && result.columns.some((column) => column.listing) && (
          <ComparisonTables result={result} />
        )}
        {selected.length >= 2 && (
          <section
            className="panel min-w-0 space-y-3 p-3"
            aria-labelledby="performance-heading"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="performance-heading">
                Historical price-return performance
              </h2>
              <button
                className="control"
                type="button"
                aria-expanded={performance}
                aria-controls="comparison-performance"
                onClick={() => update(selected, !performance)}
              >
                {performance ? "Hide performance" : "Show performance"}
              </button>
            </div>
            <div id="comparison-performance">
              {performance &&
                (loading ? (
                  <p role="status" className="secondary-text text-sm">
                    Loading performance…
                  </p>
                ) : result?.performance ? (
                  <ComparisonPerformance
                    data={result.performance}
                    columns={result.columns}
                  />
                ) : (
                  <p className="secondary-text text-sm">
                    Performance unavailable.
                  </p>
                ))}
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}

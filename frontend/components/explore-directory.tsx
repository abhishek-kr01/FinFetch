"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useInfiniteQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { ListingResults } from "@/components/listing-results";
import { MarketSelector } from "@/components/market-selector";
import { CatalogUnavailable, readCatalog } from "@/lib/api/catalog";
import { emptyScreen, screenerHref } from "@/lib/screener";
import { comparisonHref } from "@/lib/comparison";
import {
  exchangeNames,
  exploreHref,
  isExchange,
  markets,
  readMarket,
  searchLimit,
  type CatalogFilter,
} from "@/lib/market";

export function ExploreDirectory() {
  const url = useSearchParams();
  const market = readMarket(url.get("market"));
  const q = (url.get("q") ?? "").slice(0, searchLimit).trim();
  const exchangeParam = url.get("exchange");
  const exchange = isExchange(market, exchangeParam)
    ? exchangeParam
    : undefined;
  const filter = { market, q, exchange };
  const [draft, setDraft] = useState({ source: q, value: q });
  const input = draft.source === q ? draft.value : q;
  const feedback = useRef<HTMLParagraphElement>(null);

  const catalog = useInfiniteQuery({
    queryKey: ["catalog", "synthetic", "directory", market, q, exchange],
    queryFn: ({ pageParam, signal }) =>
      readCatalog(filter, 25, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    gcTime: 0,
  });
  const loading =
    catalog.isPending || (catalog.isFetching && !catalog.isFetchingNextPage);
  const pages = catalog.data?.pages ?? [];
  const rows =
    loading || catalog.isError
      ? []
      : [
          ...new Map(
            pages
              .flatMap((page) => page.items)
              .map((row) => [row.instrument_id, row] as const),
          ).values(),
        ];
  const unavailable = catalog.error instanceof CatalogUnavailable;
  const status = loading
    ? "Loading companies…"
    : unavailable
      ? "Company listings are unavailable for this market."
      : catalog.isError
        ? "Couldn’t load company listings."
        : rows.length
          ? `Showing ${rows.length} ${rows.length === 1 ? "listing" : "listings"}`
          : q || exchange
            ? "No listings match these filters."
            : "There are no listings to browse yet.";

  function apply(next: CatalogFilter) {
    if (next.market === market && next.q === q && next.exchange === exchange)
      return;
    window.history.pushState(null, "", exploreHref(next));
  }

  return (
    <AppShell
      title="Explore"
      heading="Companies"
      current="explore"
      destination="/explore"
      searchMarket={market}
    >
      <div className="max-w-5xl space-y-4">
        <div className="flex flex-wrap gap-2">
          <Link className="control" href={screenerHref(emptyScreen(market))}>
            Open Screener
          </Link>
          <Link className="control" href={comparisonHref(market)}>
            Compare companies
          </Link>
          <Link
            className="control"
            href={`/explore/calculators?market=${market}`}
          >
            Calculators
          </Link>
        </div>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            apply({ ...filter, q: input.trim() });
          }}
        >
          <div className="max-w-xl space-y-2">
            <label
              className="block text-sm font-medium"
              htmlFor="directory-query"
            >
              Company name or ticker
            </label>
            <div className="flex items-center gap-2">
              <input
                className="field"
                type="search"
                id="directory-query"
                maxLength={searchLimit}
                value={input}
                onChange={(event) =>
                  setDraft({ source: q, value: event.target.value })
                }
              />
              <button type="submit" className="control" data-variant="primary">
                Search
              </button>
            </div>
          </div>
          <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
            <MarketSelector
              value={market}
              onChange={(selected) => {
                apply({ market: selected, q });
              }}
            />
            <div className="space-y-2">
              <label
                className="secondary-text block text-[0.8125rem] leading-[1.125rem]"
                htmlFor="directory-exchange"
              >
                Exchange
              </label>
              <select
                className="field w-auto"
                id="directory-exchange"
                value={exchange ?? ""}
                onChange={(event) => {
                  const selected = event.target.value;
                  apply({
                    ...filter,
                    exchange: isExchange(market, selected)
                      ? selected
                      : undefined,
                  });
                }}
              >
                <option value="">All exchanges</option>
                {markets[market].exchanges.map((venue) => (
                  <option key={venue} value={venue}>
                    {exchangeNames[venue]}
                  </option>
                ))}
              </select>
            </div>
            {(q || exchange || input) && (
              <button
                type="button"
                className="control"
                onClick={() => {
                  setDraft({ source: "", value: "" });
                  apply({ market, q: "" });
                  document.getElementById("directory-query")?.focus();
                }}
              >
                Reset filters
              </button>
            )}
          </div>
        </form>
        <p
          ref={feedback}
          tabIndex={-1}
          role="status"
          className="secondary-text text-sm"
        >
          {markets[market].label} · {status}
        </p>
        {!loading && catalog.isError && !unavailable && (
          <button
            type="button"
            className="control"
            onClick={() => {
              feedback.current?.focus();
              void catalog.refetch();
            }}
          >
            Retry
          </button>
        )}
        {rows.length > 0 && (
          <>
            <p className="secondary-text text-sm">Synthetic example</p>
            <ListingResults rows={rows} directory />
          </>
        )}
        {rows.length > 0 && catalog.hasNextPage && (
          <button
            type="button"
            className="control"
            aria-disabled={catalog.isFetchingNextPage}
            onClick={async () => {
              if (catalog.isFetchingNextPage) return;
              const result = await catalog.fetchNextPage();
              if (!result.hasNextPage || result.isError)
                feedback.current?.focus();
            }}
          >
            {catalog.isFetchingNextPage ? "Loading more…" : "Load more"}
          </button>
        )}
      </div>
    </AppShell>
  );
}

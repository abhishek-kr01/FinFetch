"use client";

import { useEffect, useRef } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import { AppShell } from "@/components/app-shell";
import { CatalogUnavailable, readListing } from "@/lib/api/catalog";
import { exchangeNames, exploreHref, markets, type Market } from "@/lib/market";
import { rememberListing } from "@/lib/recent-listings";

export function ListingIdentity({
  id,
  market,
}: {
  id: string;
  market: Market;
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
      title={row?.issuer_name ?? "Company listing"}
      searchMarket={market}
    >
      {row ? (
        <section
          className="panel max-w-xl space-y-2 p-4 sm:p-6"
          aria-label="Listing identity"
        >
          <p className="font-semibold wrap-anywhere">{row.symbol}</p>
          <p className="secondary-text text-sm">
            {exchangeNames[row.exchange_mic]} · {markets[market].label} ·{" "}
            {row.currency} · Equity
          </p>
          <p className="secondary-text text-sm">
            Synthetic example · FinFetch fixtures
          </p>
        </section>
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
      <Link className="account-link" href={exploreHref({ market, q: "" })}>
        Back to Explore
      </Link>
    </AppShell>
  );
}

"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import { ListingResults } from "@/components/listing-results";
import {
  CatalogUnavailable,
  readCatalog,
  readListing,
} from "@/lib/api/catalog";
import { exploreHref, markets, searchLimit, type Market } from "@/lib/market";
import { recentListings } from "@/lib/recent-listings";

export function CompanySearch({
  market,
  text,
  onChange,
  onClose,
}: {
  market: Market;
  text: string;
  onChange: (text: string) => void;
  onClose: () => void;
}) {
  const [settled, setSettled] = useState("");
  const field = useRef<HTMLInputElement>(null);
  const router = useRouter();
  const scope = useAccount()?.data?.session_scope ?? "guest";
  const term = text.trim();

  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(term), 200);
    return () => window.clearTimeout(timer);
  }, [term]);

  const matches = useQuery({
    queryKey: ["catalog", "synthetic", "suggestions", market, settled],
    queryFn: ({ signal }) =>
      readCatalog({ market, q: settled }, 5, null, signal),
    enabled: Boolean(term) && term === settled,
    gcTime: 0,
  });
  const recent = useQuery({
    queryKey: ["catalog", "synthetic", "recent", scope, market],
    queryFn: async ({ signal }) => {
      const rows = await Promise.allSettled(
        recentListings(market, scope).map((id) =>
          readListing(id, market, signal),
        ),
      );
      return rows.flatMap((row) =>
        row.status === "fulfilled" ? [row.value] : [],
      );
    },
    enabled: !term,
    gcTime: 0,
  });
  const loading =
    Boolean(term) &&
    (settled !== term || matches.isFetching || matches.isPending);
  const rows =
    !loading && term && !matches.isError ? (matches.data?.items ?? []) : [];
  const recentRows = !term && !recent.isFetching ? (recent.data ?? []) : [];
  const unavailable = !loading && matches.error instanceof CatalogUnavailable;
  const href = exploreHref({ market, q: term });
  const message = !term
    ? "Enter a company name or ticker."
    : loading
      ? "Searching…"
      : unavailable
        ? "Company search is unavailable for this market."
        : matches.isError
          ? "Couldn’t load matches."
          : rows.length
            ? `${rows.length}${matches.data?.next_cursor ? "+" : ""} matches shown`
            : "No matching companies in this market.";

  function navigateKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const results = [
      ...event.currentTarget.querySelectorAll<HTMLAnchorElement>(
        "[data-search-result]",
      ),
    ];
    const from = results.findIndex((row) => row === event.target);
    if (!results.length || (from < 0 && event.target !== field.current)) return;
    event.preventDefault();
    const next = event.key === "ArrowDown" ? from + 1 : from - 1;
    (results[next] ?? field.current)?.focus();
  }

  return (
    <div className="mt-4 space-y-3" onKeyDown={navigateKeys}>
      <p className="secondary-text text-sm">Market: {markets[market].name}</p>
      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (!term) return;
          onClose();
          router.push(href);
        }}
      >
        <label className="block text-sm font-medium" htmlFor="workspace-search">
          Company name or ticker
        </label>
        <div className="flex items-center gap-2">
          <input
            ref={field}
            id="workspace-search"
            data-search-field
            className="field"
            type="search"
            value={text}
            maxLength={searchLimit}
            onChange={(event) => onChange(event.target.value)}
            aria-describedby="search-feedback"
          />
          <button
            type="button"
            className="control"
            disabled={!text}
            onClick={() => {
              onChange("");
              field.current?.focus();
            }}
          >
            Clear
          </button>
        </div>
      </form>
      <p id="search-feedback" className="secondary-text text-sm" role="status">
        {message}
      </p>
      {term && !loading && matches.isError && !unavailable && (
        <button
          type="button"
          className="control"
          onClick={() => {
            field.current?.focus();
            void matches.refetch();
          }}
        >
          Retry
        </button>
      )}
      {rows.length > 0 && (
        <section aria-label="Matching companies" className="space-y-2">
          <p className="secondary-text text-sm">Synthetic example</p>
          <ListingResults rows={rows} onNavigate={onClose} />
        </section>
      )}
      {recentRows.length > 0 && (
        <section className="space-y-2" aria-labelledby="recent-listings-title">
          <h3 id="recent-listings-title" className="font-medium">
            Recent views
          </h3>
          <p className="secondary-text text-sm">Synthetic example</p>
          <ListingResults rows={recentRows} onNavigate={onClose} />
        </section>
      )}
      {term && (
        <Link className="account-link" href={href} onClick={onClose}>
          See all results in Explore
        </Link>
      )}
    </div>
  );
}

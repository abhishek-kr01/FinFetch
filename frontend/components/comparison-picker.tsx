"use client";

import { useRef, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { MarketSelector } from "@/components/market-selector";
import {
  CatalogUnavailable,
  readCatalog,
  type Listing,
} from "@/lib/api/catalog";
import type { Selection } from "@/lib/comparison";
import { errorMessage } from "@/lib/api/account";
import { exchangeNames, markets, searchLimit, type Market } from "@/lib/market";

export function ComparisonPicker({
  selected,
  market: initialMarket,
  choose,
  replace,
  watchlist = false,
  disabled = false,
}: {
  selected: Pick<Selection, "instrument_id">[];
  market: Market;
  choose: (listing: Listing, replace?: number) => void | Promise<void>;
  replace?: number;
  watchlist?: boolean;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [market, setMarket] = useState(initialMarket);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const busy = useRef(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const query = useInfiniteQuery({
    queryKey: ["catalog", "synthetic", "picker", market, text.trim()],
    queryFn: ({ signal, pageParam }) =>
      readCatalog({ market, q: text.trim() }, 5, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: open,
    gcTime: 0,
  });
  const rows =
    query.isError || (query.isFetching && !query.isFetchingNextPage)
      ? []
      : (query.data?.pages.flatMap((page) => page.items) ?? []);
  const label = replace === undefined ? "Add company" : "Replace";
  return (
    <>
      <button
        ref={trigger}
        type="button"
        className="control"
        data-variant={
          replace === undefined && (watchlist || selected.length < 2)
            ? "primary"
            : undefined
        }
        disabled={
          disabled ||
          (!watchlist && replace === undefined && selected.length >= 5)
        }
        aria-haspopup="dialog"
        aria-label={
          replace === undefined ? label : `Replace listing ${replace + 1}`
        }
        onClick={() => {
          setMarket(initialMarket);
          setError("");
          setOpen(true);
          dialog.current?.showModal();
          input.current?.focus();
        }}
      >
        {replace === undefined ? "+ Add company" : label}
      </button>
      <dialog
        ref={dialog}
        className="shell-dialog space-y-4"
        aria-label={replace === undefined ? "Add company" : "Replace company"}
        onClose={() => {
          setOpen(false);
          if (trigger.current?.disabled)
            document
              .getElementById(
                watchlist ? "watchlist-feedback" : "comparison-count",
              )
              ?.focus();
          else trigger.current?.focus();
        }}
      >
        <div className="flex items-center justify-between gap-3">
          <h2>{replace === undefined ? "Add company" : "Replace company"}</h2>
          <button
            className="control"
            type="button"
            onClick={() => dialog.current?.close()}
          >
            Close
          </button>
        </div>
        <MarketSelector value={market} onChange={setMarket} />
        <label
          className="block text-sm font-medium"
          htmlFor={`compare-search-${replace ?? "new"}`}
        >
          Company name or ticker
        </label>
        <input
          ref={input}
          id={`compare-search-${replace ?? "new"}`}
          className="field"
          type="search"
          maxLength={searchLimit}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <p role="status" className="secondary-text text-sm">
          {query.isFetching && !query.isFetchingNextPage
            ? "Searching…"
            : query.error instanceof CatalogUnavailable
              ? "Company search is unavailable for this market."
              : query.isError
                ? "Couldn’t load companies."
                : rows.length
                  ? `${rows.length} listings · Synthetic example data`
                  : "No matching listings."}
        </p>
        {error && (
          <p role="alert" className="text-sm text-[var(--error)]">
            {error}
          </p>
        )}
        {query.isError && !(query.error instanceof CatalogUnavailable) && (
          <button
            type="button"
            className="control"
            onClick={() => void query.refetch()}
          >
            Retry
          </button>
        )}
        <ul className="divide-y divide-[var(--divider)]">
          {rows.map((row) => {
            const duplicate = selected.some(
              (item) => item.instrument_id === row.instrument_id,
            );
            return (
              <li
                key={row.instrument_id}
                className="flex flex-wrap items-center justify-between gap-2 py-3"
              >
                <div className="min-w-0">
                  <p className="font-medium wrap-anywhere">{row.issuer_name}</p>
                  <p className="secondary-text text-sm">
                    {row.symbol} · {exchangeNames[row.exchange_mic]} ·{" "}
                    {markets[row.market].label} · {row.currency}
                  </p>
                </div>
                <button
                  type="button"
                  className="control"
                  aria-label={`${duplicate ? (watchlist ? "Already added" : "Already selected") : watchlist ? "Add" : "Select"} ${row.issuer_name} on ${exchangeNames[row.exchange_mic]}`}
                  disabled={duplicate || saving}
                  onClick={async () => {
                    if (busy.current) return;
                    busy.current = true;
                    setSaving(true);
                    setError("");
                    try {
                      await choose(row, replace);
                      dialog.current?.close();
                    } catch (failure) {
                      setError(errorMessage(failure));
                    } finally {
                      busy.current = false;
                      setSaving(false);
                    }
                  }}
                >
                  {duplicate
                    ? watchlist
                      ? "Already added"
                      : "Already selected"
                    : watchlist
                      ? "Add"
                      : "Select"}
                </button>
              </li>
            );
          })}
        </ul>
        {query.hasNextPage && (
          <button
            type="button"
            className="control"
            disabled={query.isFetchingNextPage}
            onClick={() => void query.fetchNextPage()}
          >
            Load more
          </button>
        )}
      </dialog>
    </>
  );
}

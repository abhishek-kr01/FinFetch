"use client";

import { useId, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Dialog,
  Feedback,
  Submit,
  useAction,
} from "@/components/account/controls";
import { WatchlistConfirm } from "@/components/watchlist-actions";
import { AlertEntry } from "@/components/alert-controls";
import type { Listing } from "@/lib/api/catalog";
import { readMemberResearch, type WatchlistMember } from "@/lib/api/watchlists";
import { companyHref, dateText } from "@/lib/company-research";
import { exchangeNames } from "@/lib/market";

function number(value: string, currency: string, digits = 2) {
  return new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value as `${number}`);
}

function percent(value: string | null | undefined, ratio = false) {
  if (value == null) return "Unavailable";
  // Percent presentation only. API computations use exact decimals.
  return (
    new Intl.NumberFormat("en-US", {
      style: ratio ? "percent" : "decimal",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
      signDisplay: "exceptZero",
    }).format(value as `${number}`) + (ratio ? "" : "%")
  );
}

function NoteForm({
  note,
  save,
  close,
}: {
  note: string;
  save: (note: string) => Promise<unknown>;
  close: () => void;
}) {
  const [value, setValue] = useState(note);
  const id = useId();
  const action = useAction();
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!action.busy)
          void action.run(async () => {
            await save(value);
            close();
          });
      }}
    >
      <label className="block font-medium text-sm" htmlFor={id}>
        Private note (optional)
      </label>
      <textarea
        id={id}
        className="field min-h-28"
        maxLength={500}
        value={value}
        onChange={(event) => setValue(event.target.value)}
      />
      <p className="secondary-text text-xs">
        Only visible to you. {value.length}/500 characters
      </p>
      <Feedback error>{action.error}</Feedback>
      <div className="flex justify-end gap-2">
        <button type="button" className="control" onClick={close}>
          Cancel
        </button>
        <Submit busy={action.busy}>Save note</Submit>
      </div>
    </form>
  );
}

export function WatchlistMembers({
  items,
  listName,
  reorder,
  move,
  saveNote,
  remove,
  busy,
  refreshing,
}: {
  items: WatchlistMember[];
  listName: string;
  reorder: boolean;
  move: (instrument: string, position: number) => void;
  saveNote: (instrument: string, note: string) => Promise<unknown>;
  remove: (instrument: string) => Promise<unknown>;
  busy: boolean;
  refreshing: boolean;
}) {
  return (
    <div
      className="panel table-scroll relative min-w-0"
      role="region"
      aria-label="Watchlist companies"
      aria-busy={refreshing}
      tabIndex={0}
    >
      <table className="data-table min-w-[42rem] text-sm">
        <caption className="sr-only">Watchlist companies</caption>
        <thead>
          <tr>
            <th scope="col">Company</th>
            <th scope="col">Latest price</th>
            <th scope="col">1D change</th>
            <th scope="col">Quote date &amp; source</th>
            <th scope="col">{reorder ? "Reorder" : "Actions"}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item, index) => {
            const listing = item.listing;
            const name =
              listing?.issuer_name ?? `Unavailable listing ${index + 1}`;
            const quote =
              !refreshing && item.quote?.availability === "available"
                ? item.quote
                : null;
            const gain = refreshing ? null : item.change?.value;
            return (
              <tr key={item.instrument_id}>
                <th scope="row" className="align-top min-w-44 font-normal">
                  {listing ? (
                    <>
                      <Link
                        className="font-semibold text-[var(--brand)] hover:underline"
                        href={companyHref(
                          listing.instrument_id,
                          listing.market,
                          "overview",
                        )}
                      >
                        {name}
                      </Link>
                      <p className="secondary-text text-xs mt-1">
                        {listing.symbol} · {exchangeNames[listing.exchange_mic]}{" "}
                        · {listing.currency}
                      </p>
                    </>
                  ) : (
                    <span className="font-semibold">{name}</span>
                  )}
                  {item.note && (
                    <p className="secondary-text text-xs mt-2 max-w-56 wrap-anywhere line-clamp-2">
                      {item.note}
                    </p>
                  )}
                </th>
                <td className="align-top whitespace-nowrap">
                  {quote?.price && quote.currency ? (
                    `${number(quote.price, quote.currency)} ${quote.currency}`
                  ) : (
                    <span className="secondary-text">Unavailable</span>
                  )}
                </td>
                <td
                  className="align-top whitespace-nowrap"
                  style={{
                    color:
                      gain && Number(gain) !== 0
                        ? Number(gain) > 0
                          ? "var(--market-up)"
                          : "var(--market-down)"
                        : undefined,
                  }}
                >
                  {percent(gain)}
                </td>
                <td className="align-top text-xs secondary-text">
                  {quote?.trading_date ? (
                    <>
                      <p>{dateText.format(new Date(quote.trading_date))}</p>
                      <p>
                        {quote.freshness === "stale"
                          ? "Historical close · Stale at snapshot"
                          : "Historical EOD"}
                      </p>
                      <p>FinFetch synthetic fixture</p>
                      {gain != null && <p>Change: split-adjusted</p>}
                    </>
                  ) : (
                    <p>Quote unavailable</p>
                  )}
                </td>
                <td className="align-top">
                  <div className="flex flex-wrap gap-2 min-w-32">
                    {reorder ? (
                      <>
                        <button
                          type="button"
                          className="control"
                          disabled={busy || index === 0}
                          aria-label={`Move up: ${name}`}
                          onClick={() => move(item.instrument_id, index - 1)}
                        >
                          Move up
                        </button>
                        <button
                          type="button"
                          className="control"
                          disabled={busy || index === items.length - 1}
                          aria-label={`Move down: ${name}`}
                          onClick={() => move(item.instrument_id, index + 1)}
                        >
                          Move down
                        </button>
                      </>
                    ) : (
                      <>
                        <Dialog
                          title={`Notes for ${name}`}
                          trigger="Notes"
                          triggerLabel={`Notes for ${name}`}
                        >
                          {(close) => (
                            <NoteForm
                              note={item.note}
                              save={(note) =>
                                saveNote(item.instrument_id, note)
                              }
                              close={close}
                            />
                          )}
                        </Dialog>
                        <WatchlistConfirm
                          title="Remove company"
                          trigger="Remove"
                          triggerLabel={`Remove ${name}`}
                          description={`Remove ${name} from “${listName}”?`}
                          actionLabel="Remove company"
                          confirm={() => remove(item.instrument_id)}
                        />
                        {listing && <AlertEntry listing={listing} />}
                      </>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function WatchlistQuickResearch({
  listId,
  listing,
  queryKey,
}: {
  listId: string;
  listing: Listing;
  queryKey: readonly unknown[];
}) {
  const [expanded, setExpanded] = useState(false);
  const query = useQuery({
    queryKey: [...queryKey, "research", listId, listing.instrument_id],
    queryFn: ({ signal }) => readMemberResearch(listId, listing, signal),
    enabled: expanded,
    gcTime: 0,
  });
  const data = query.isSuccess && !query.isFetching ? query.data : null;
  return (
    <details
      className="panel p-3"
      onToggle={(event) => setExpanded(event.currentTarget.open)}
    >
      <summary className="control w-fit" data-variant="quiet">
        Quick fundamentals &amp; performance
      </summary>
      {expanded && (
        <div className="space-y-3 mt-3">
          <h3 className="font-medium">{listing.issuer_name}</h3>
          {query.isFetching ? (
            <p role="status">Loading company research…</p>
          ) : query.isError ? (
            <>
              <p>Company research unavailable.</p>
              <button
                type="button"
                className="control"
                onClick={() => void query.refetch()}
              >
                Retry
              </button>
            </>
          ) : (
            data && (
              <>
                <dl className="grid gap-3 sm:grid-cols-3 text-sm">
                  <div>
                    <dt className="secondary-text">Annual revenue</dt>
                    <dd className="font-semibold">
                      {data.revenue != null && data.reporting_currency
                        ? `${number(data.revenue, data.reporting_currency)} ${data.reporting_currency}`
                        : "Unavailable"}
                    </dd>
                  </div>
                  <div>
                    <dt className="secondary-text">Net profit margin</dt>
                    <dd className="font-semibold">
                      {percent(data.margin?.value, true)}
                    </dd>
                  </div>
                  <div>
                    <dt className="secondary-text">Historical price return</dt>
                    <dd className="font-semibold">
                      {percent(data.performance?.value, true)}
                    </dd>
                  </div>
                </dl>
                {data.period_end && (
                  <p className="secondary-text text-xs">
                    Annual period ended{" "}
                    {dateText.format(new Date(data.period_end))} ·{" "}
                    {data.basis === "us_gaap"
                      ? "US GAAP"
                      : data.basis === "ind_as"
                        ? "Ind AS"
                        : "IFRS"}{" "}
                    · {data.reporting_currency} · Synthetic filing
                  </p>
                )}
                {data.return_start && data.return_end && (
                  <p className="secondary-text text-xs">
                    {dateText.format(new Date(data.return_start))} –{" "}
                    {dateText.format(new Date(data.return_end))} ·
                    Split-adjusted · Synthetic historical data
                  </p>
                )}
              </>
            )
          )}
          <Link
            className="account-link"
            href={companyHref(
              listing.instrument_id,
              listing.market,
              "overview",
            )}
          >
            Open Company Overview
          </Link>
        </div>
      )}
    </details>
  );
}

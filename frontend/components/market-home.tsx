"use client";

import { useId, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AppShell, SearchCompaniesButton } from "@/components/app-shell";
import {
  markets,
  readMarketHome,
  type HomeSample,
  type Market,
} from "@/lib/api/market-home";

const choices = [
  ["US", "US"],
  ["IN", "India"],
] as const;

export function MarketHome() {
  const [market, setMarket] = useState<Market>("US");
  const selector = useId();
  const status = useRef<HTMLParagraphElement>(null);
  const marketName = markets[market].name;
  const snapshot = useQuery({
    queryKey: ["market-home", "synthetic", market],
    queryFn: ({ signal }) => readMarketHome(market, signal),
    gcTime: 0,
  });
  const sample = snapshot.isFetching || snapshot.isError ? null : snapshot.data;
  const feedback =
    snapshot.isFetching || snapshot.isPending
      ? "Checking market data…"
      : snapshot.isError
        ? "Couldn’t load market data."
        : sample
          ? "Demo coverage · Current market status unavailable"
          : "Market status and prices unavailable";

  return (
    <AppShell
      title="Home"
      current="home"
      searchMarket={{
        code: market === "US" ? "US" : "India",
        label: marketName,
      }}
    >
      <p className="secondary-text">
        Choose a market to see available data and start researching.
      </p>
      <fieldset className="min-w-0">
        <legend className="secondary-text mb-2 text-[0.8125rem] leading-[1.125rem]">
          Market
        </legend>
        <div className="flex flex-wrap gap-2">
          {choices.map(([code, label]) => (
            <label key={code} className="control selectable-control min-w-20">
              <input
                className="sr-only"
                name={selector}
                type="radio"
                value={code}
                checked={market === code}
                onChange={() => setMarket(code)}
              />
              {market === code && <span aria-hidden="true">✓</span>}
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p
          ref={status}
          role="status"
          tabIndex={-1}
          className="secondary-text text-[0.8125rem] leading-[1.125rem]"
        >
          <span className="font-medium">{marketName}</span> · {feedback}
        </p>
        {snapshot.isError && (
          <button
            type="button"
            className="control"
            onClick={() => {
              status.current?.focus();
              void snapshot.refetch();
            }}
          >
            Retry
          </button>
        )}
      </div>
      <SearchCompaniesButton />
      {sample && <SyntheticSample sample={sample} />}
    </AppShell>
  );
}

function SyntheticSample({
  sample: { listing, quote },
}: {
  sample: HomeSample;
}) {
  const date = new Intl.DateTimeFormat("en-GB", {
    timeZone: listing.timezone,
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(new Date(quote.as_of));
  const price = new Intl.NumberFormat(
    listing.market === "IN" ? "en-IN" : "en-US",
    {
      style: "currency",
      currency: quote.currency,
      currencyDisplay: "code",
      maximumFractionDigits: 8,
    },
  ).format(quote.price);

  return (
    <section
      className="panel max-w-xl space-y-3 p-4 sm:p-6"
      aria-labelledby="sample-title"
    >
      <h2 id="sample-title">Synthetic example</h2>
      <div className="flex flex-wrap items-start justify-between gap-x-5 gap-y-2">
        <div>
          <p className="font-semibold">{listing.symbol}</p>
          <p className="secondary-text text-sm">{listing.issuer_name}</p>
        </div>
        <div className="tabular-nums">
          <p className="font-semibold">{price}</p>
          <p className="text-sm" data-freshness={quote.freshness}>
            {quote.freshness === "stale"
              ? "Stale demo close"
              : "Latest demo close"}
          </p>
        </div>
      </div>
      <p className="secondary-text text-[0.8125rem] leading-[1.125rem]">
        FinFetch synthetic fixtures · As of{" "}
        <time dateTime={quote.as_of}>{date}</time>
      </p>
    </section>
  );
}

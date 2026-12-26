import Link from "next/link";
import { exchangeNames } from "@/lib/market";
import type { Listing } from "@/lib/api/catalog";
import { AddToWatchlist } from "@/components/watchlist-actions";

export function ListingResults({
  rows,
  directory = false,
  onNavigate,
}: {
  rows: Listing[];
  directory?: boolean;
  onNavigate?: () => void;
}) {
  return (
    <ul
      className="panel divide-y divide-[var(--divider)]"
      aria-label="Company listings"
    >
      {directory && (
        <li
          aria-hidden="true"
          className="directory-columns secondary-text hidden gap-3 rounded-t-xl bg-[var(--neutral-hover)] px-4 py-3 text-sm font-medium md:grid"
        >
          <span>Ticker</span>
          <span>Company</span>
          <span>Exchange</span>
          <span>Currency</span>
          <span>Type</span>
        </li>
      )}
      {rows.map((row) => (
        <li key={row.instrument_id}>
          <Link
            href={`/companies/${row.instrument_id}?market=${row.market}`}
            prefetch={false}
            onClick={onNavigate}
            data-search-result={directory ? undefined : ""}
            className={`relative block min-h-11 rounded-lg px-4 py-3 hover:bg-[var(--neutral-hover)] focus-visible:z-10 ${directory ? "directory-columns" : ""}`}
          >
            <span className="wrap-anywhere font-semibold">{row.symbol}</span>{" "}
            <span className="wrap-anywhere">{row.issuer_name}</span>
            <span className="secondary-text mt-1 block text-sm">
              {exchangeNames[row.exchange_mic]}
            </span>{" "}
            <span className="secondary-text text-sm">{row.currency}</span>{" "}
            <span className="secondary-text text-sm">Equity</span>
          </Link>
          <AddToWatchlist listing={row} inResults />
        </li>
      ))}
    </ul>
  );
}

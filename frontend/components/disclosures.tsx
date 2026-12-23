"use client";

import Link from "next/link";
import { AskAi } from "@/components/ask-ai";
import { useState } from "react";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { NewsSections } from "@/components/news-sections";
import { MarketSelector } from "@/components/market-selector";
import { PageState } from "@/components/page-state";
import { useAccount } from "@/components/account/provider";
import { Feedback, useAction } from "@/components/account/controls";
import { readReportBookmarks, writeReportBookmark } from "@/lib/api/library";
import { readCatalog, readListing } from "@/lib/api/catalog";
import { readWatchlists } from "@/lib/api/watchlists";
import {
  type Disclosure,
  type DisclosureFilter,
  newsSectionHref,
  readDisclosures,
} from "@/lib/api/disclosures";
import { signInFor } from "@/lib/account-navigation";
import { exchangeNames, type Market } from "@/lib/market";

const reportKinds = [
  ["annual", "Annual reports"],
  ["quarterly", "Quarterly reports"],
  ["presentation", "Presentations"],
  ["other", "Other reports"],
];
const eventKinds = [
  ["earnings", "Earnings"],
  ["dividend", "Dividends"],
  ["corporate_action", "Corporate actions"],
  ["economic", "Economic events"],
  ["market_holiday", "Market holidays"],
];
const formatDay = (value: string) =>
  new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(new Date(value));
const formatStamp = (value: string, zone: string) =>
  new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: zone,
  }).format(new Date(value));

type Props = {
  section: "reports" | "events";
  initialMarket: Market;
  initialCompany: string;
  initialWatchlist: string;
};

export function Disclosures(props: Props) {
  const account = useAccount(true);
  const [market, setMarket] = useState(props.initialMarket);
  return (
    <AppShell
      title="News"
      current="news"
      destination="/news"
      searchMarket={market}
    >
      <Workspace
        key={`${props.section}-${market}-${account.data?.session_scope ?? "guest"}`}
        {...props}
        market={market}
        setMarket={setMarket}
        initialCompany={
          market === props.initialMarket ? props.initialCompany : ""
        }
      />
    </AppShell>
  );
}

function Workspace({
  section,
  market,
  setMarket,
  initialCompany,
  initialWatchlist,
}: Props & { market: Market; setMarket: (market: Market) => void }) {
  const account = useAccount(true);
  const scope = account.data?.session_scope ?? "guest";
  const verified = Boolean(
    account.data?.account?.verified && account.data.session_scope,
  );
  const isReport = section === "reports";
  const [company, setCompany] = useState(initialCompany);
  const [watchlist, setWatchlist] = useState(initialWatchlist);
  const [myLists, setMyLists] = useState(Boolean(initialWatchlist));
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [after, setAfter] = useState("");
  const [through, setThrough] = useState("");
  const [days, setDays] = useState("30");
  const [more, setMore] = useState(Boolean(initialCompany));
  const lists = useQuery({
    queryKey: ["account", "watchlists", scope, "lists"],
    queryFn: ({ signal }) => readWatchlists(signal),
    enabled: verified && myLists,
    gcTime: 0,
  });
  const listRows = lists.isSuccess ? lists.data : [];
  const listId =
    listRows.find((row) => row.id === watchlist)?.id ?? listRows[0]?.id ?? "";
  const catalog = useInfiniteQuery({
    queryKey: ["catalog", "synthetic", "disclosure-companies", market],
    queryFn: ({ signal, pageParam }) =>
      readCatalog({ market, q: "" }, 25, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: more,
    gcTime: 0,
  });
  const selected = useQuery({
    queryKey: ["catalog", "synthetic", "listing", market, company],
    queryFn: ({ signal }) => readListing(company, market, signal),
    enabled: Boolean(company),
    gcTime: 0,
  });
  const options = new Map(
    catalog.data?.pages
      .flatMap((page) => page.items)
      .map((item) => [item.instrument_id, item]),
  );
  if (selected.data && !selected.isError)
    options.set(selected.data.instrument_id, selected.data);
  const invalidRange = Boolean(after && through && after > through);
  const filter: DisclosureFilter = {
    section,
    market,
    company,
    watchlist: myLists ? listId : "",
    q,
    kind,
    after,
    through,
    days,
  };
  const blocked = myLists && (!verified || !listId);
  const feed = useInfiniteQuery({
    queryKey: ["account", "news", scope, "disclosures", filter],
    queryFn: ({ signal, pageParam }) =>
      readDisclosures(filter, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled:
      !blocked && !invalidRange && Boolean(account.data || account.failed),
    gcTime: 0,
  });
  const pages = feed.isSuccess ? feed.data.pages : [];
  const rows = [
    ...new Map(
      pages.flatMap((page) => page.items).map((item) => [item.id, item]),
    ).values(),
  ];
  const first = pages[0];
  const active = first?.sources.some((source) => source.last_success_at);
  const unavailable = first?.sources.some(
    (source) => source.status !== "fresh",
  );
  function clear() {
    setCompany("");
    setDraft("");
    setQ("");
    setKind("");
    setAfter("");
    setThrough("");
    setDays("30");
    setMyLists(false);
  }
  return (
    <div className="max-w-5xl min-w-0 space-y-5">
      <NewsSections
        current={section}
        market={market}
        company={company}
        watchlist={myLists ? listId : ""}
      />
      <div className="space-y-1">
        <h2 className="text-xl font-semibold">
          {isReport ? "Reports" : "Events"}
        </h2>
        <p className="secondary-text text-sm">
          {isReport
            ? "Find issuer filings and original reports."
            : "Track scheduled financial and economic events."}
        </p>
      </div>
      <MarketSelector value={market} onChange={setMarket} />
      {!isReport && (
        <div
          className="flex flex-wrap gap-2"
          role="group"
          aria-label="Event date range"
        >
          {["14", "30", "90"].map((value) => (
            <button
              key={value}
              type="button"
              className="control company-selection"
              aria-pressed={days === value && !after && !through}
              onClick={() => {
                setDays(value);
                setAfter("");
                setThrough("");
              }}
            >
              Next {value} days
            </button>
          ))}
          <button
            type="button"
            className="control company-selection"
            aria-pressed={myLists}
            onClick={() => setMyLists(!myLists)}
          >
            My watchlists
          </button>
        </div>
      )}
      {myLists &&
        (!verified ? (
          <PageState
            action={
              <Link
                className="control"
                href={
                  account.data?.account
                    ? "/account/verify"
                    : signInFor(newsSectionHref(section, market))
                }
              >
                {" "}
                {account.data?.account ? "Verify email" : "Sign in"}{" "}
              </Link>
            }
          >
            Sign in with a verified account to filter by your watchlists.
          </PageState>
        ) : lists.isError ? (
          <PageState
            announcement="alert"
            action={
              <button className="control" onClick={() => void lists.refetch()}>
                Retry
              </button>
            }
          >
            Couldn’t load watchlists.
          </PageState>
        ) : lists.isPending ? (
          <p role="status">Loading watchlists…</p>
        ) : listRows.length === 0 ? (
          <PageState
            action={
              <Link className="control" href="/watchlists">
                Create watchlist
              </Link>
            }
          >
            You have no watchlists yet.
          </PageState>
        ) : (
          <label className="block max-w-sm text-sm font-medium">
            Select watchlist
            <select
              className="field mt-2"
              value={listId}
              onChange={(e) => setWatchlist(e.target.value)}
            >
              {listRows.map((row) => (
                <option value={row.id} key={row.id}>
                  {row.name} ({row.count})
                </option>
              ))}
            </select>
          </label>
        ))}
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(draft.trim());
        }}
      >
        <label
          className="block text-sm font-medium"
          htmlFor="disclosure-search"
        >
          {isReport
            ? "Search reports and companies"
            : "Search events and companies"}
        </label>
        <div className="flex gap-2">
          <input
            id="disclosure-search"
            type="search"
            className="field min-w-0"
            maxLength={100}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button className="control" type="submit">
            Search
          </button>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="min-w-0 flex-1 text-sm font-medium sm:flex-none">
            {isReport ? "Report type" : "Event type"}
            <select
              className="field mt-2"
              value={kind}
              onChange={(e) => setKind(e.target.value)}
            >
              <option value="">All types</option>
              {(isReport ? reportKinds : eventKinds).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="control"
            aria-expanded={more}
            aria-controls="disclosure-filters"
            onClick={() => setMore(!more)}
          >
            More filters
          </button>
          <button type="button" className="control" onClick={clear}>
            Clear filters
          </button>
        </div>
        <div
          id="disclosure-filters"
          hidden={!more}
          className="panel grid min-w-0 gap-3 p-3 sm:grid-cols-3"
        >
          <label className="min-w-0 text-sm font-medium">
            Company
            <select
              className="field mt-2"
              value={company}
              onChange={(e) => setCompany(e.target.value)}
            >
              <option value="">All companies</option>
              {company && !options.has(company) && (
                <option value={company}>Selected listing (unavailable)</option>
              )}
              {[...options.values()].map((item) => (
                <option key={item.instrument_id} value={item.instrument_id}>
                  {item.issuer_name} ({item.symbol} ·{" "}
                  {exchangeNames[item.exchange_mic]})
                </option>
              ))}
            </select>
            {catalog.isError && (
              <span className="secondary-text block text-xs">
                Listing coverage unavailable. Search issuer names above.
              </span>
            )}
          </label>
          {catalog.hasNextPage && (
            <button
              className="control"
              type="button"
              onClick={() => void catalog.fetchNextPage()}
            >
              Load more companies
            </button>
          )}
          <label className="min-w-0 text-sm font-medium">
            {isReport ? "Filed on or after" : "From date"}
            <input
              className="field mt-2"
              type="date"
              value={after}
              onChange={(e) => setAfter(e.target.value)}
            />
          </label>
          <label className="min-w-0 text-sm font-medium">
            {isReport ? "Filed on or before" : "Through date"}
            <input
              className="field mt-2"
              type="date"
              value={through}
              onChange={(e) => setThrough(e.target.value)}
            />
          </label>
        </div>
      </form>
      {invalidRange ? (
        <PageState announcement="alert">Choose a valid date range.</PageState>
      ) : (
        !blocked &&
        (feed.isPending ? (
          <p role="status" className="secondary-text">
            Loading {section}…
          </p>
        ) : feed.isError || (feed.isFetching && !feed.isFetchingNextPage) ? (
          <PageState
            announcement={feed.isError ? "alert" : "status"}
            action={
              feed.isError ? (
                <button className="control" onClick={() => void feed.refetch()}>
                  Retry
                </button>
              ) : undefined
            }
          >
            {feed.isError ? "Couldn’t load results." : "Refreshing results…"}
          </PageState>
        ) : (
          <>
            {unavailable && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <p className="secondary-text">
                  Some source coverage is unavailable or cached.
                </p>
                <button className="control" onClick={() => void feed.refetch()}>
                  Refresh
                </button>
              </div>
            )}
            {first?.coverage_unavailable || !active ? (
              <PageState>
                Coverage unavailable for these sources or permissions.
              </PageState>
            ) : rows.length === 0 ? (
              <PageState>
                No matching {section} in the selected range.
              </PageState>
            ) : (
              <ul
                className="panel divide-y divide-[var(--divider)]"
                aria-label={isReport ? "Report results" : "Upcoming events"}
              >
                {rows.map((row, index) => (
                  <li key={row.id}>
                    {"starts_on" in row &&
                      (index === 0 ||
                        !("starts_on" in (rows[index - 1] ?? {})) ||
                        (rows[index - 1] as typeof row).starts_on !==
                          row.starts_on) && (
                        <div className="border-b border-[var(--divider)] px-4 py-2 secondary-text text-sm font-medium">
                          {formatDay(row.starts_on)}
                        </div>
                      )}
                    <DisclosureRow row={row} />
                  </li>
                ))}
              </ul>
            )}
            {feed.hasNextPage && (
              <button
                className="control"
                onClick={() => void feed.fetchNextPage()}
                disabled={feed.isFetchingNextPage}
              >
                {feed.isFetchingNextPage ? "Loading…" : "Load more"}
              </button>
            )}
          </>
        ))
      )}
    </div>
  );
}

function DisclosureRow({ row }: { row: Disclosure }) {
  const isReport = "form" in row;
  const labels = isReport ? reportKinds : eventKinds;
  return (
    <article className="min-w-0 space-y-2 p-4 sm:p-5">
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs secondary-text">
        {row.mode === "synthetic" ? (
          <span>Synthetic example</span>
        ) : (
          <span>Original source metadata</span>
        )}
        <span>
          {labels.find(([value]) => value === row.kind)?.[1] ?? row.kind}
        </span>
        {row.source_status !== "fresh" && (
          <span className="text-[var(--warning)]">
            Cached ·{" "}
            {row.source_status === "stale" ? "Stale" : "Source unavailable"}
          </span>
        )}
        {isReport ? (
          row.amended && <span>Amended</span>
        ) : (
          <span className="capitalize">{row.status}</span>
        )}
      </div>
      <h3 className="font-semibold wrap-anywhere">{row.title}</h3>
      <p className="secondary-text text-sm">
        {row.company && <>{row.company} · </>}
        {row.publisher}
      </p>
      {isReport ? (
        <div className="secondary-text text-sm space-y-1">
          <p>
            {row.form} · Period end{" "}
            {row.period_end ? formatDay(row.period_end) : "unavailable"}
          </p>
          <p>
            Filed{" "}
            <time dateTime={row.filing_date}>{formatDay(row.filing_date)}</time>{" "}
            ·{" "}
            {row.accepted_at
              ? `Accepted ${formatStamp(row.accepted_at, "UTC")} UTC`
              : "Date only"}
          </p>
        </div>
      ) : (
        <div className="secondary-text text-sm space-y-1">
          <p>
            <time dateTime={row.starts_on}>{formatDay(row.starts_on)}</time>
            {row.ends_on !== row.starts_on && (
              <>
                {" "}
                – <time dateTime={row.ends_on}>{formatDay(row.ends_on)}</time>
              </>
            )}{" "}
            ·{" "}
            {row.starts_at
              ? formatStamp(row.starts_at, row.zone)
              : "Date only · time not announced"}{" "}
            · {row.zone}
          </p>
          {row.publication_date && (
            <p>Announced {formatDay(row.publication_date)}</p>
          )}
          {row.revision > 1 && <p>Schedule revision {row.revision}</p>}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {isReport && <ReportSave id={row.id} />}
        {row.mode === "synthetic" && (
          <AskAi
            context={{
              kind: isReport ? "reports" : "events",
              market: row.market,
              id: row.id,
            }}
            question={
              isReport
                ? "What filing metadata is available for this report?"
                : "What dates and status are available for this event?"
            }
            from={`/news?market=${row.market}&section=${isReport ? "reports" : "events"}`}
          />
        )}
        {row.listings.map((item) => (
          <Link
            className="control"
            key={item.instrument_id}
            href={`/companies/${item.instrument_id}?market=${row.market}`}
          >
            Open {item.symbol} · {exchangeNames[item.exchange_mic]}
          </Link>
        ))}
        {row.original_url && (
          <a
            className="control"
            href={row.original_url}
            target="_blank"
            rel="noopener noreferrer"
          >
            Open source <span aria-hidden="true">↗</span>
            <span className="sr-only"> (new tab)</span>
          </a>
        )}
      </div>
      <p className="secondary-text text-xs">
        Checked {formatStamp(row.revalidated_at, "UTC")} UTC
      </p>
    </article>
  );
}

function ReportSave({ id }: { id: string }) {
  const account = useAccount(true);
  const scope = account.data?.session_scope;
  const cache = useQueryClient();
  const key = ["account", "library", scope, "report-bookmarks"] as const;
  const enabled = Boolean(
    scope && account.data?.account?.verified && account.data.fixtures,
  );
  const list = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => readReportBookmarks(signal),
    enabled,
    gcTime: 0,
  });
  const [feedback, setFeedback] = useState("");
  const action = useAction();
  if (!enabled) return null;
  const saved = Boolean(list.data?.includes(id));
  return (
    <div className="space-y-2">
      <button
        type="button"
        className="control"
        aria-pressed={saved}
        disabled={action.busy || !list.isSuccess || list.isFetching}
        onClick={() =>
          void action.run(async () => {
            if (!account.data?.csrf) return;
            await writeReportBookmark(account.data.csrf, id, !saved);
            await cache.invalidateQueries({
              queryKey: ["account", "library", scope],
            });
            setFeedback(saved ? "Removed from Library." : "Saved to Library.");
          })
        }
      >
        {saved ? "Saved" : "Save to Library"}
      </button>
      <Feedback>{feedback}</Feedback>
      <Feedback error>
        {action.error ||
          (list.isError ? "Could not load saved report status." : "")}
      </Feedback>
    </div>
  );
}

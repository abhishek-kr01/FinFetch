"use client";

import Link from "next/link";
import { AskAi } from "@/components/ask-ai";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useState } from "react";
import { NewsSections } from "@/components/news-sections";
import { AppShell } from "@/components/app-shell";
import { MarketSelector } from "@/components/market-selector";
import { PageState } from "@/components/page-state";
import { useAccount } from "@/components/account/provider";
import { useAction } from "@/components/account/controls";
import { readWatchlists } from "@/lib/api/watchlists";
import { readCatalog, readListing } from "@/lib/api/catalog";
import {
  readNews,
  writeBookmark,
  type NewsArticle,
  type NewsFilter,
  type NewsView,
} from "@/lib/api/news";
import { signInFor } from "@/lib/account-navigation";
import { exchangeNames, markets, type Market } from "@/lib/market";

const views = [
  ["all", "All news"],
  ["watchlist", "My watchlists"],
  ["saved", "Saved"],
] as const;

export function News({
  initialMarket,
  initialCompany,
  initialWatchlist,
}: {
  initialMarket: Market;
  initialCompany: string;
  initialWatchlist: string;
}) {
  const account = useAccount(true);
  const [market, setMarket] = useState(initialMarket);
  return (
    <AppShell
      title="News"
      current="news"
      destination="/news"
      searchMarket={market}
    >
      <NewsWorkspace
        key={account.data?.session_scope ?? "guest"}
        market={market}
        setMarket={setMarket}
        initialCompany={market === initialMarket ? initialCompany : ""}
        initialWatchlist={initialWatchlist}
      />
    </AppShell>
  );
}

function NewsWorkspace({
  market,
  setMarket,
  initialCompany,
  initialWatchlist,
}: {
  market: Market;
  setMarket: (market: Market) => void;
  initialCompany: string;
  initialWatchlist: string;
}) {
  const account = useAccount(true);
  const cache = useQueryClient();
  const scope = account.data?.session_scope ?? "guest";
  const verified = Boolean(
    account.data?.account?.verified && account.data.session_scope,
  );
  const [view, setView] = useState<NewsView>(
    initialWatchlist ? "watchlist" : "all",
  );
  const [company, setCompany] = useState(initialCompany);
  const [watchlist, setWatchlist] = useState(initialWatchlist);
  const [draft, setDraft] = useState("");
  const [q, setQuery] = useState("");
  const [after, setAfter] = useState("");
  const [sector, setSector] = useState("");
  const [filters, setFilters] = useState(Boolean(initialCompany));
  const [feedback, setFeedback] = useState<{
    text: string;
    article?: NewsArticle;
    saved?: boolean;
  }>();
  const action = useAction();
  const key = ["account", "news", scope] as const;
  const lists = useQuery({
    queryKey: ["account", "watchlists", scope, "lists"],
    queryFn: ({ signal }) => readWatchlists(signal),
    enabled: verified && view === "watchlist",
    gcTime: 0,
  });
  const listRows = lists.isSuccess ? lists.data : [];
  const listId =
    listRows.find((row) => row.id === watchlist)?.id ?? listRows[0]?.id ?? "";
  const companies = useInfiniteQuery({
    queryKey: ["catalog", "synthetic", "news-companies", market],
    queryFn: ({ signal, pageParam }) =>
      readCatalog({ market, q: "" }, 25, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: filters,
    gcTime: 0,
  });
  const selected = useQuery({
    queryKey: ["catalog", "synthetic", "listing", market, company],
    queryFn: ({ signal }) => readListing(company, market, signal),
    enabled: Boolean(company),
    gcTime: 0,
  });
  const options = new Map(
    companies.data?.pages
      .flatMap((p) => p.items)
      .map((item) => [item.instrument_id, item]) ?? [],
  );
  if (selected.data && !selected.isError)
    options.set(selected.data.instrument_id, selected.data);
  const filter: NewsFilter = {
    market,
    view,
    q,
    company,
    watchlist: listId,
    after,
    sector,
  };
  const needsLogin = view !== "all" && !verified;
  const canRead = !needsLogin && (view !== "watchlist" || Boolean(listId));
  const feed = useInfiniteQuery({
    queryKey: [...key, filter],
    queryFn: ({ signal, pageParam }) => readNews(filter, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: canRead && Boolean(account.data || account.failed),
    gcTime: 0,
  });
  const pages = feed.isSuccess ? feed.data.pages : [];
  const first = pages[0];
  const rows = [
    ...new Map(
      pages.flatMap((page) => page.items).map((item) => [item.id, item]),
    ).values(),
  ];
  const refreshing = feed.isFetching && !feed.isFetchingNextPage;
  const stale =
    first?.sources.filter(
      (source) =>
        source.status === "stale" ||
        source.status === "failed" ||
        source.status === "unavailable",
    ) ?? [];

  function clearFilters() {
    setDraft("");
    setQuery("");
    setCompany("");
    setAfter("");
    setSector("");
  }
  function changeMarket(value: Market) {
    setMarket(value);
    clearFilters();
    setFeedback(undefined);
  }
  function bookmark(article: NewsArticle, saved: boolean) {
    if (!verified || !account.data?.csrf) return;
    const csrf = account.data.csrf;
    void action.run(async () => {
      await writeBookmark(csrf, article.id, saved);
      setFeedback({
        text: saved ? "Bookmarked article." : "Removed from Saved.",
        article,
        saved,
      });
      await cache.invalidateQueries({ queryKey: key });
      document.getElementById("news-feedback")?.focus();
    });
  }

  return (
    <div className="max-w-5xl min-w-0 space-y-4">
      <NewsSections
        current="news"
        market={market}
        company={company}
        watchlist={view === "watchlist" ? listId : ""}
      />
      <p className="secondary-text text-sm">
        Financial news from first-party sources and labeled synthetic examples.
      </p>
      <MarketSelector value={market} onChange={changeMarket} />
      <div className="flex flex-wrap gap-2" role="group" aria-label="News feed">
        {views.map(([id, label]) => (
          <button
            type="button"
            key={id}
            className="control flex-1 sm:flex-none company-selection"
            aria-pressed={view === id}
            onClick={() => {
              setView(id);
              setFeedback(undefined);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {needsLogin ? (
        <PageState
          action={
            <div className="flex flex-wrap gap-2">
              <Link
                className="control"
                data-variant="primary"
                href={
                  account.data?.account ? "/account/verify" : signInFor("/news")
                }
              >
                {account.data?.account ? "Verify email" : "Sign in"}
              </Link>
              <button className="control" onClick={() => setView("all")}>
                Continue as guest
              </button>
            </div>
          }
        >
          Sign in with a verified account to use My watchlists and Saved news.
        </PageState>
      ) : (
        <>
          {view === "watchlist" && (
            <div className="space-y-2">
              {lists.isError ? (
                <PageState
                  announcement="alert"
                  action={
                    <button
                      className="control"
                      onClick={() => void lists.refetch()}
                    >
                      Retry
                    </button>
                  }
                >
                  Couldn’t load watchlists.
                </PageState>
              ) : lists.isPending ? (
                <p role="status">Loading watchlists…</p>
              ) : listRows.length ? (
                <div className="max-w-sm space-y-2">
                  <label
                    className="block text-sm font-medium"
                    htmlFor="news-watchlist"
                  >
                    Select watchlist
                  </label>
                  <select
                    id="news-watchlist"
                    value={listId}
                    className="field"
                    onChange={(event) => setWatchlist(event.target.value)}
                  >
                    {listRows.map((row) => (
                      <option key={row.id} value={row.id}>
                        {row.name} ({row.count})
                      </option>
                    ))}
                  </select>
                </div>
              ) : (
                <PageState
                  action={
                    <Link href="/watchlists" className="control">
                      Create watchlist
                    </Link>
                  }
                >
                  You have no watchlists yet.
                </PageState>
              )}
            </div>
          )}
          <form
            className="space-y-3"
            onSubmit={(event) => {
              event.preventDefault();
              setQuery(draft.trim());
            }}
          >
            <div className="space-y-2">
              <label
                htmlFor="news-search"
                className="block text-sm font-medium"
              >
                Search headlines and companies
              </label>
              <div className="flex gap-2">
                <input
                  id="news-search"
                  className="field"
                  type="search"
                  value={draft}
                  maxLength={100}
                  onChange={(event) => setDraft(event.target.value)}
                />
                <button className="control" type="submit">
                  Search
                </button>
              </div>
            </div>
            <button
              type="button"
              className="control"
              aria-expanded={filters}
              aria-controls="news-filters"
              onClick={() => setFilters(!filters)}
            >
              More filters
            </button>
            <div
              id="news-filters"
              hidden={!filters}
              className="panel grid min-w-0 gap-3 p-3 sm:grid-cols-3"
            >
              <div className="min-w-0 space-y-2">
                <label
                  htmlFor="news-company"
                  className="block text-sm font-medium"
                >
                  Company
                </label>
                <select
                  id="news-company"
                  className="field"
                  value={company}
                  onChange={(event) => setCompany(event.target.value)}
                >
                  <option value="">
                    All {markets[market].label} companies
                  </option>
                  {company && !options.has(company) && (
                    <option value={company}>
                      Selected listing (unavailable)
                    </option>
                  )}
                  {[...options.values()].map((row) => (
                    <option key={row.instrument_id} value={row.instrument_id}>
                      {row.issuer_name} ({row.symbol} ·{" "}
                      {exchangeNames[row.exchange_mic]})
                    </option>
                  ))}
                </select>
                {companies.hasNextPage && (
                  <button
                    type="button"
                    className="control"
                    onClick={() => void companies.fetchNextPage()}
                  >
                    Load more companies
                  </button>
                )}
                {companies.isError && (
                  <p className="secondary-text text-xs">
                    Company coverage unavailable.
                  </p>
                )}
              </div>
              <div className="min-w-0 space-y-2">
                <label
                  htmlFor="news-date"
                  className="block text-sm font-medium"
                >
                  Published on or after
                </label>
                <input
                  type="date"
                  id="news-date"
                  className="field"
                  value={after}
                  onChange={(event) => setAfter(event.target.value)}
                />
              </div>
              <div className="min-w-0 space-y-2">
                <label
                  htmlFor="news-sector"
                  className="block text-sm font-medium"
                >
                  Sector
                </label>
                <select
                  id="news-sector"
                  className="field"
                  value={sector}
                  onChange={(event) => setSector(event.target.value)}
                >
                  <option value="">All supported sectors</option>
                  {sector && !first?.sectors.includes(sector) && (
                    <option value={sector}>{sector}</option>
                  )}
                  {first?.sectors.map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
                {!first?.sectors.length && !sector && (
                  <p className="secondary-text text-xs">
                    Sector coverage unavailable.
                  </p>
                )}
              </div>
            </div>
            {(q || company || after || sector) && (
              <button type="button" className="control" onClick={clearFilters}>
                Clear filters
              </button>
            )}
          </form>
          {canRead && (
            <>
              {feed.isError ? (
                <PageState
                  announcement="alert"
                  action={
                    <button
                      className="control"
                      onClick={() => void feed.refetch()}
                    >
                      Retry
                    </button>
                  }
                >
                  Couldn’t load news.
                </PageState>
              ) : feed.isPending || refreshing ? (
                <p role="status">Loading latest headlines…</p>
              ) : (
                <>
                  {stale.length > 0 && (
                    <div className="panel p-3 flex flex-wrap justify-between items-center gap-2">
                      <p className="text-sm secondary-text">
                        {stale.length} of {first?.sources.length} sources are
                        stale or unavailable. Cached headlines are labeled.
                      </p>
                      <button
                        className="control"
                        onClick={() => void feed.refetch()}
                      >
                        Refresh
                      </button>
                    </div>
                  )}
                  {first?.sources
                    .filter((source) => source.invalid_items > 0)
                    .map((source) => (
                      <p
                        className="secondary-text text-sm"
                        key={source.publisher}
                      >
                        {source.publisher}: {source.invalid_items}{" "}
                        {source.invalid_items === 1
                          ? "entry omitted"
                          : "entries omitted"}{" "}
                        because source metadata could not be validated.
                      </p>
                    ))}
                  {first?.coverage_unavailable ||
                  !first?.sources.some(
                    (source) =>
                      source.status === "fresh" || source.last_success_at,
                  ) ? (
                    <PageState>
                      Coverage unavailable for this listing or permission level.
                    </PageState>
                  ) : rows.length === 0 ? (
                    <PageState>
                      {" "}
                      {view === "saved" && !q
                        ? "No saved headlines yet."
                        : "No matching headlines."}
                    </PageState>
                  ) : (
                    <ul
                      className="panel divide-y divide-[var(--divider)]"
                      aria-label="News headlines"
                    >
                      {rows.map((article) => (
                        <li key={article.id}>
                          <NewsRow
                            article={article}
                            busy={action.busy}
                            verified={verified}
                            bookmark={(saved) => bookmark(article, saved)}
                          />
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
              )}
            </>
          )}
        </>
      )}
      <div id="news-feedback" tabIndex={-1} className="space-y-2">
        <p role="status" className="secondary-text text-sm">
          {feedback?.text}
        </p>
        {feedback?.article && (
          <button
            className="control"
            disabled={action.busy}
            onClick={() => bookmark(feedback.article!, !feedback.saved)}
          >
            {feedback.saved ? "Undo" : "Re-save"}
          </button>
        )}
        {action.error && (
          <p role="alert" className="text-sm text-[var(--error)]">
            {action.error}
          </p>
        )}
      </div>
    </div>
  );
}

function NewsRow({
  article,
  verified,
  bookmark,
  busy,
}: {
  article: NewsArticle;
  verified: boolean;
  bookmark: (value: boolean) => void;
  busy: boolean;
}) {
  const day = new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(new Date(article.published_date));
  const timestamp = article.published_at
    ? new Intl.DateTimeFormat("en-GB", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "UTC",
      }).format(new Date(article.published_at)) + " UTC"
    : day + " (Date only — time unavailable)";
  return (
    <article className="space-y-2 min-w-0 p-4 sm:p-5">
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs secondary-text">
        <span>
          {article.mode === "synthetic"
            ? "Synthetic example"
            : "Original agency announcement"}
        </span>
        <span>{article.category}</span>
        {article.sector && <span>{article.sector}</span>}
        {article.source_status !== "fresh" && (
          <span className="text-[var(--warning)]">
            Cached ·{" "}
            {article.source_status === "failed"
              ? "Source unavailable"
              : "Stale"}
          </span>
        )}
      </div>
      <h2 className="text-base font-semibold wrap-anywhere">
        {article.headline}
      </h2>
      <p className="secondary-text text-sm">
        {article.publisher} ·{" "}
        <time dateTime={article.published_at ?? article.published_date}>
          {timestamp}
        </time>
      </p>
      {article.companies.length > 0 && (
        <ul className="flex flex-wrap gap-x-3 text-sm">
          {article.companies.map((company) => (
            <li key={company.instrument_id}>
              <Link
                className="account-link"
                href={`/companies/${company.instrument_id}?market=${article.market}`}
              >
                {company.issuer_name} ({company.symbol} ·{" "}
                {exchangeNames[company.exchange_mic]})
              </Link>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        {article.mode === "synthetic" && (
          <AskAi
            context={{ kind: "news", market: article.market, id: article.id }}
            question="What source and publication information is available for this headline?"
            from={`/news?market=${article.market}`}
          />
        )}
        {verified ? (
          <button
            className="control"
            disabled={busy}
            aria-pressed={article.bookmarked}
            aria-label={`${article.bookmarked ? "Saved, remove bookmark" : "Bookmark"}: ${article.headline}`}
            onClick={() => bookmark(!article.bookmarked)}
          >
            {article.bookmarked ? "Saved" : "Bookmark"}
          </button>
        ) : (
          <Link className="control" href={signInFor("/news")}>
            Sign in to bookmark
          </Link>
        )}
        {article.original_url ? (
          <a
            href={article.original_url}
            className="control"
            target="_blank"
            rel="noopener noreferrer"
          >
            Open source <span aria-hidden="true">↗</span>
            <span className="sr-only"> (new tab)</span>
          </a>
        ) : (
          <span className="secondary-text self-center text-xs">
            Synthetic example · no external source
          </span>
        )}
      </div>
    </article>
  );
}

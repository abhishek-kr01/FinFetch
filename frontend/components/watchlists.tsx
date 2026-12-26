"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { AskAi } from "@/components/ask-ai";
import { AlertsWorkspace, WatchlistSections } from "@/components/alerts";
import { PageState } from "@/components/page-state";
import { Feedback, useAction } from "@/components/account/controls";
import { ComparisonPicker } from "@/components/comparison-picker";
import { useAccount } from "@/components/account/provider";
import {
  useWatchlistAccess,
  WatchlistConfirm,
  WatchlistNameDialog,
} from "@/components/watchlist-actions";
import {
  WatchlistMembers,
  WatchlistQuickResearch,
} from "@/components/watchlist-members";
import {
  addWatchlistMember,
  createWatchlist,
  deleteWatchlist,
  deleteWatchlistMember,
  readWatchlist,
  readWatchlists,
  renameWatchlist,
  updateWatchlistMember,
} from "@/lib/api/watchlists";

export function Watchlists({ showAlerts = false }: { showAlerts?: boolean }) {
  const account = useAccount(true);
  if (!account.data?.account?.verified)
    return (
      <AppShell
        title="Access denied"
        restricted="Watchlists"
        destination={showAlerts ? "/watchlists?view=alerts" : "/watchlists"}
      />
    );
  return (
    <AppShell title="Watchlists" current="watchlists" destination="/watchlists">
      <WatchlistSections current={showAlerts ? "alerts" : "lists"} />
      {showAlerts ? (
        <AlertsWorkspace key={account.data.session_scope ?? "guest"} />
      ) : (
        <WatchlistWorkspace key={account.data.session_scope ?? "guest"} />
      )}
    </AppShell>
  );
}

function WatchlistWorkspace() {
  const { key, enabled, change } = useWatchlistAccess();
  const [selected, setSelected] = useState("");
  const [researchId, setResearchId] = useState("");
  const [reorder, setReorder] = useState(false);
  const [message, setMessage] = useState("");
  const action = useAction();
  const listsQuery = useQuery({
    queryKey: [...key, "lists"],
    queryFn: ({ signal }) => readWatchlists(signal),
    enabled,
    gcTime: 0,
  });
  const lists = listsQuery.isSuccess ? listsQuery.data : [];
  const current = lists.find((row) => row.id === selected) ?? lists[0];
  const id = current?.id;
  const details = useQuery({
    queryKey: [...key, "list", id],
    queryFn: ({ signal }) => readWatchlist(id!, signal),
    enabled: Boolean(enabled && id),
    gcTime: 0,
  });
  const data = details.isSuccess ? details.data : null;
  const items = data?.items ?? [];
  const withListings = items.flatMap((item) =>
    item.listing ? [item.listing] : [],
  );
  const researchListing =
    withListings.find((item) => item.instrument_id === researchId) ??
    withListings[0];

  async function create(name: string) {
    const row = await change((csrf) => createWatchlist(csrf, name));
    setSelected(row.id);
    setMessage("Watchlist created.");
    setReorder(false);
  }

  function announce(text: string) {
    setMessage(text);
  }
  return (
    <div className="max-w-6xl min-w-0 space-y-5">
      <p className="secondary-text text-sm">
        Organize companies you want to follow across the US and Indian markets.
      </p>
      {listsQuery.isError ? (
        <PageState
          announcement="alert"
          action={
            <button
              className="control"
              onClick={() => void listsQuery.refetch()}
            >
              Retry
            </button>
          }
        >
          Couldn’t load watchlists.
        </PageState>
      ) : listsQuery.isPending ? (
        <p role="status">Loading watchlists…</p>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-3">
            {lists.length > 0 && (
              <div className="space-y-2 min-w-0 w-full sm:w-80">
                <label
                  htmlFor="watchlist-selector"
                  className="secondary-text block text-sm"
                >
                  Select watchlist
                </label>
                <select
                  id="watchlist-selector"
                  className="field"
                  value={id}
                  onChange={(event) => {
                    setSelected(event.target.value);
                    setResearchId("");
                    setReorder(false);
                    setMessage("");
                  }}
                >
                  {lists.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.name} ({row.count})
                    </option>
                  ))}
                </select>
              </div>
            )}
            <WatchlistNameDialog
              title="Create watchlist"
              trigger="Create watchlist"
              primary={!lists.length}
              disabled={lists.length >= 20}
              save={create}
            />
          </div>
          {!lists.length && (
            <PageState>
              Create your first watchlist to follow companies.
            </PageState>
          )}
          {current && (
            <section
              className="space-y-4 min-w-0"
              aria-labelledby="selected-watchlist-heading"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <h2 id="selected-watchlist-heading" className="wrap-anywhere">
                    {current.name}
                  </h2>
                  <p className="secondary-text text-xs mt-1">
                    {current.count}{" "}
                    {current.count === 1 ? "company" : "companies"} · Synthetic
                    example data
                  </p>
                </div>
                <div className="flex flex-wrap gap-2 w-full sm:w-auto">
                  <Link
                    className="control"
                    href={`/news?view=watchlist&watchlist=${current.id}`}
                  >
                    Watchlist news
                  </Link>
                  <ComparisonPicker
                    key={current.id}
                    selected={items}
                    market="US"
                    watchlist
                    disabled={!data || items.length >= 50}
                    choose={async (listing) => {
                      await change((csrf) =>
                        addWatchlistMember(csrf, current.id, listing),
                      );
                      announce("Company added.");
                    }}
                  />
                  {data && (
                    <AskAi
                      context={{ kind: "watchlist", id: current.id }}
                      question="Which listings in this watchlist are available for research?"
                      from="/watchlists"
                    />
                  )}
                  <button
                    className="control"
                    aria-pressed={reorder}
                    disabled={!data || items.length < 2}
                    type="button"
                    onClick={() => setReorder(!reorder)}
                  >
                    {reorder ? "Done reordering" : "Reorder"}
                  </button>
                  <WatchlistNameDialog
                    key={`rename:${current.id}`}
                    title="Rename watchlist"
                    trigger="Rename"
                    name={current.name}
                    save={async (name) => {
                      await change((csrf) =>
                        renameWatchlist(csrf, current.id, name),
                      );
                      announce("Watchlist renamed.");
                    }}
                  />
                  <WatchlistConfirm
                    key={`delete:${current.id}`}
                    title="Delete watchlist"
                    trigger="Delete"
                    description={`Delete “${current.name}”? This removes its saved companies and private notes.`}
                    actionLabel="Delete watchlist"
                    confirm={async () => {
                      await change((csrf) => deleteWatchlist(csrf, current.id));
                      setSelected("");
                      setResearchId("");
                      setReorder(false);
                      announce("Watchlist deleted.");
                    }}
                  />
                </div>
              </div>
              {details.isError ? (
                <PageState
                  announcement="alert"
                  action={
                    <button
                      className="control"
                      onClick={() => void details.refetch()}
                    >
                      Retry
                    </button>
                  }
                >
                  Couldn’t load watchlist companies.
                </PageState>
              ) : details.isPending ? (
                <p role="status">Loading companies…</p>
              ) : (
                data &&
                (items.length ? (
                  <>
                    <WatchlistMembers
                      items={items}
                      refreshing={details.isFetching}
                      listName={current.name}
                      reorder={reorder}
                      busy={action.busy}
                      move={(instrument, position) =>
                        void action.run(async () => {
                          await change((csrf) =>
                            updateWatchlistMember(
                              csrf,
                              current.id,
                              instrument,
                              { position },
                            ),
                          );
                          announce("Company moved.");
                          document
                            .getElementById("watchlist-feedback")
                            ?.focus();
                        })
                      }
                      saveNote={async (instrument, note) => {
                        await change((csrf) =>
                          updateWatchlistMember(csrf, current.id, instrument, {
                            note,
                          }),
                        );
                        announce("Note saved.");
                      }}
                      remove={async (instrument) => {
                        await change((csrf) =>
                          deleteWatchlistMember(csrf, current.id, instrument),
                        );
                        announce("Company removed.");
                        document.getElementById("watchlist-feedback")?.focus();
                      }}
                    />
                    {researchListing && (
                      <div className="space-y-2">
                        <label
                          className="secondary-text text-sm"
                          htmlFor="watchlist-research-company"
                        >
                          Company research
                        </label>
                        <select
                          id="watchlist-research-company"
                          className="field max-w-md block"
                          value={researchListing.instrument_id}
                          onChange={(event) =>
                            setResearchId(event.target.value)
                          }
                        >
                          {withListings.map((listing) => (
                            <option
                              key={listing.instrument_id}
                              value={listing.instrument_id}
                            >
                              {listing.issuer_name} · {listing.exchange_mic}
                            </option>
                          ))}
                        </select>
                        <WatchlistQuickResearch
                          key={`${current.id}:${researchListing.instrument_id}`}
                          listId={current.id}
                          listing={researchListing}
                          queryKey={key}
                        />
                      </div>
                    )}
                  </>
                ) : (
                  <PageState>
                    Add a company to start monitoring this watchlist.
                  </PageState>
                ))
              )}
            </section>
          )}
        </>
      )}
      <Feedback error>{action.error}</Feedback>
      <p
        role="status"
        id="watchlist-feedback"
        tabIndex={-1}
        className="secondary-text text-sm"
      >
        {message}
      </p>
    </div>
  );
}

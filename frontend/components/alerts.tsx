"use client";

import Link from "next/link";
import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import {
  AlertDialog,
  conditionText,
  formatStamp,
  useAlertAccess,
  useRules,
} from "@/components/alert-controls";
import { useAccount } from "@/components/account/provider";
import { Feedback, useAction } from "@/components/account/controls";
import { WatchlistConfirm } from "@/components/watchlist-actions";
import { PageState } from "@/components/page-state";
import {
  deleteAlert,
  markRead,
  readInbox,
  updateAlert,
  type Notification,
} from "@/lib/api/alerts";
import { exchangeNames, markets } from "@/lib/market";

const statuses = {
  active: "Active",
  paused: "Paused",
  awaiting_data: "Awaiting data",
  unavailable: "Unavailable",
};

export function WatchlistSections({
  current,
}: {
  current: "lists" | "alerts";
}) {
  return (
    <nav aria-label="Watchlist sections" className="flex flex-wrap gap-2">
      <Link
        href="/watchlists"
        className="control flex-1 sm:flex-none"
        aria-current={current === "lists" ? "page" : undefined}
        data-variant={current === "lists" ? "primary" : undefined}
      >
        Watchlists
      </Link>
      <Link
        href="/watchlists?view=alerts"
        className="control flex-1 sm:flex-none"
        aria-current={current === "alerts" ? "page" : undefined}
        data-variant={current === "alerts" ? "primary" : undefined}
      >
        Alerts
      </Link>
    </nav>
  );
}

export function AlertsWorkspace() {
  const { query, change } = useRules();
  const action = useAction();
  const [message, setMessage] = useState("");
  const data = query.isSuccess ? query.data : undefined;
  return (
    <div className="max-w-5xl space-y-4 min-w-0">
      <div className="flex flex-wrap justify-between items-start gap-3">
        <div className="space-y-1">
          <h2>Alerts</h2>
          <p className="secondary-text text-sm">
            Monitor price thresholds and one-day percentage movements.
          </p>
        </div>
        <AlertDialog
          markets={data?.eligible_markets ?? []}
          disabled={!data?.eligible_markets.length}
          complete={setMessage}
        />
      </div>
      <p className="secondary-text text-sm">
        Synthetic example · Simulated end-of-day updates · In-app delivery
      </p>
      {data && data.eligible_markets.length === 0 && (
        <p
          role="status"
          className="rounded-lg bg-[var(--warning-bg)] text-[var(--warning)] p-3 text-sm"
        >
          Monitoring requires a qualified financial data source. The local alert
          simulation is unavailable.
        </p>
      )}
      {query.isError ? (
        <PageState
          announcement="alert"
          action={
            <button className="control" onClick={() => void query.refetch()}>
              Retry
            </button>
          }
        >
          Couldn’t load alerts.
        </PageState>
      ) : !data ? (
        <p role="status" className="secondary-text">
          Loading alerts…
        </p>
      ) : data.items.length === 0 ? (
        <PageState>
          Create your first alert when monitoring is available. Choose a listing
          and a price or percentage threshold.
        </PageState>
      ) : (
        <ul className="space-y-3" aria-label="Configured alerts">
          {data.items.map((rule) => (
            <li className="panel min-w-0 p-4 sm:p-5 space-y-3" key={rule.id}>
              <div className="flex flex-wrap justify-between items-start gap-3">
                <div className="min-w-0 space-y-1">
                  <p className="text-xs secondary-text">
                    {statuses[rule.status]}
                  </p>
                  <h3 className="font-semibold wrap-anywhere">
                    {rule.listing?.issuer_name ?? "Unavailable listing"}
                  </h3>
                  {rule.listing && (
                    <p className="secondary-text text-sm">
                      {rule.listing.symbol} ·{" "}
                      {exchangeNames[rule.listing.exchange_mic]} ·{" "}
                      {rule.currency}
                    </p>
                  )}
                  <p className="text-sm font-medium wrap-anywhere">
                    {conditionText(rule)}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <AlertDialog
                    rule={rule}
                    markets={data.eligible_markets}
                    disabled={
                      !rule.listing ||
                      !data.eligible_markets.includes(rule.market)
                    }
                    complete={setMessage}
                  />
                  <button
                    className="control"
                    type="button"
                    disabled={
                      action.busy ||
                      (!rule.enabled &&
                        !data.eligible_markets.includes(rule.market))
                    }
                    aria-label={`${rule.enabled ? "Pause" : "Resume"} alert for ${rule.listing?.symbol ?? "unavailable listing"}`}
                    onClick={() =>
                      void action.run(async () => {
                        await change((csrf) =>
                          updateAlert(csrf, rule.id, {
                            enabled: !rule.enabled,
                          }),
                        );
                        setMessage(
                          rule.enabled ? "Alert paused." : "Alert resumed.",
                        );
                      })
                    }
                  >
                    {rule.enabled ? "Pause" : "Resume"}
                  </button>
                  <WatchlistConfirm
                    title="Delete alert"
                    trigger="Delete"
                    triggerLabel={`Delete alert for ${rule.listing?.symbol ?? "unavailable listing"}`}
                    description="Delete this alert? Monitoring stops and previously received notifications remain."
                    actionLabel="Delete alert"
                    confirm={async () => {
                      await change((csrf) => deleteAlert(csrf, rule.id));
                      setMessage("Alert deleted.");
                    }}
                  />
                </div>
              </div>
              <div className="secondary-text text-sm space-y-1">
                {rule.status === "unavailable" ? (
                  <p>
                    Monitoring unavailable for this source or permission level.
                  </p>
                ) : rule.status === "awaiting_data" ? (
                  <p>First eligible observation will establish the baseline.</p>
                ) : null}
                {rule.last_evaluated_at && (
                  <p>
                    Last evaluated {formatStamp(rule.last_evaluated_at, "UTC")}
                  </p>
                )}
                <p>
                  {rule.last_triggered_at
                    ? `Last triggered ${formatStamp(rule.last_triggered_at, "UTC")}`
                    : "Not yet triggered"}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Feedback>{message}</Feedback>
      <Feedback error>{action.error}</Feedback>
    </div>
  );
}

export function Notifications() {
  const account = useAccount(true);
  if (!account.data?.account?.verified)
    return (
      <AppShell
        title="Access denied"
        restricted="Notifications"
        destination="/notifications"
      />
    );
  return (
    <AppShell title="Notifications" destination="/notifications">
      <InboxWorkspace key={account.data.session_scope ?? "guest"} />
    </AppShell>
  );
}

function InboxWorkspace() {
  const { key, enabled, change } = useAlertAccess();
  const [unread, setUnread] = useState(false);
  const [message, setMessage] = useState("");
  const action = useAction();
  const query = useInfiniteQuery({
    queryKey: [...key, "notifications", unread],
    queryFn: ({ signal, pageParam }) => readInbox(unread, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled,
    gcTime: 0,
  });
  const pages =
    query.isSuccess && (!query.isFetching || query.isFetchingNextPage)
      ? query.data.pages
      : [];
  const rows = [
    ...new Map(
      pages.flatMap((page) => page.items).map((item) => [item.id, item]),
    ).values(),
  ];
  const toggle = (item: Notification) =>
    void action.run(async () => {
      await change((csrf) => markRead(csrf, item.id, item.read_at === null));
      setMessage(
        item.read_at === null ? "Marked as read." : "Marked as unread.",
      );
      document.getElementById("notification-feedback")?.focus();
    });
  return (
    <div className="max-w-5xl min-w-0 space-y-4">
      <p className="secondary-text text-sm">
        In-app delivery active. Email delivery requires a verified sender and
        eligible free delivery.{" "}
        <Link className="account-link" href="/settings">
          Account settings
        </Link>
      </p>
      <p className="secondary-text text-sm">Synthetic example data</p>
      <div
        role="group"
        aria-label="Notification filter"
        className="flex flex-wrap gap-2"
      >
        <button
          className="control company-selection"
          data-variant={!unread ? "primary" : undefined}
          aria-pressed={!unread}
          onClick={() => setUnread(false)}
        >
          All
        </button>
        <button
          className="control company-selection"
          data-variant={unread ? "primary" : undefined}
          aria-pressed={unread}
          onClick={() => setUnread(true)}
        >
          Unread{pages[0] && ` (${pages[0].unread_count})`}
        </button>
      </div>
      {query.isError ? (
        <PageState
          announcement="alert"
          action={
            <button className="control" onClick={() => void query.refetch()}>
              Retry
            </button>
          }
        >
          Couldn’t load notifications.
        </PageState>
      ) : !pages.length ? (
        <p role="status" className="secondary-text">
          Loading notifications…
        </p>
      ) : rows.length === 0 ? (
        <PageState>
          {unread ? "No unread notifications." : "No notifications yet."}
        </PageState>
      ) : (
        <ul
          className="panel divide-y divide-[var(--divider)]"
          aria-label="Notifications"
        >
          {rows.map((item) => (
            <li key={item.id} className="min-w-0 p-4 sm:p-5 space-y-2">
              <div className="flex flex-wrap gap-3 justify-between text-xs secondary-text">
                <span
                  className={
                    item.read_at === null
                      ? "font-semibold text-[var(--brand)]"
                      : ""
                  }
                >
                  {item.read_at === null ? "Unread" : "Read"}
                </span>
                <span>Notified {formatStamp(item.created_at, "UTC")}</span>
              </div>
              {item.listing &&
              item.observation_at &&
              item.observed_value !== null &&
              item.close !== null ? (
                <>
                  <h2 className="text-base font-semibold wrap-anywhere">
                    {item.listing.issuer_name} ({item.listing.symbol} ·{" "}
                    {exchangeNames[item.listing.exchange_mic]})
                  </h2>
                  <p className="text-sm">
                    {conditionText(item)} · Observed{" "}
                    {item.kind === "price"
                      ? `${item.currency} ${item.observed_value}`
                      : `${item.observed_value}% (close ${item.currency} ${item.close})`}
                  </p>
                  <p className="secondary-text text-xs">
                    Synthetic EOD · As of{" "}
                    {formatStamp(
                      item.observation_at,
                      markets[item.market].timezone,
                    )}
                  </p>
                  <Link
                    className="control mr-2"
                    href={`/companies/${item.listing.instrument_id}?market=${item.market}`}
                  >
                    Open company
                  </Link>
                </>
              ) : (
                <>
                  <h2 className="text-base font-semibold">
                    Alert notification
                  </h2>
                  <p className="secondary-text text-sm">
                    Source details unavailable under current permissions.
                  </p>
                </>
              )}
              <button
                className="control"
                disabled={action.busy}
                onClick={() => toggle(item)}
              >
                {item.read_at === null ? "Mark as read" : "Mark as unread"}
              </button>
            </li>
          ))}
        </ul>
      )}
      {query.hasNextPage && (
        <button
          className="control"
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Load more
        </button>
      )}
      <div id="notification-feedback" tabIndex={-1}>
        <Feedback>{message}</Feedback>
        <Feedback error>{action.error}</Feedback>
      </div>
    </div>
  );
}

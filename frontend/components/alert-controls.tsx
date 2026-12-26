"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import {
  Dialog,
  Feedback,
  Field,
  Submit,
  useAction,
} from "@/components/account/controls";
import { ComparisonPicker } from "@/components/comparison-picker";
import { AccountError } from "@/lib/api/account";
import {
  readAlerts,
  readInbox,
  createAlert,
  updateAlert,
  type Alert,
  type RuleCondition,
} from "@/lib/api/alerts";
import type { Listing } from "@/lib/api/catalog";
import { exchangeNames, type Market } from "@/lib/market";

export function useAlertAccess() {
  const account = useAccount(true);
  const scope = account.data?.session_scope;
  const cache = useQueryClient();
  const key = ["account", "alerts", scope] as const;
  const enabled = Boolean(
    account.data?.fixtures && account.data.account?.verified && scope,
  );
  async function change<T>(work: (csrf: string) => Promise<T>): Promise<T> {
    if (!enabled || !account.data?.csrf)
      throw new AccountError("Sign in to continue.", "sign_in_required");
    try {
      const result = await work(account.data.csrf);
      await cache.invalidateQueries({ queryKey: key });
      return result;
    } catch (error) {
      if (
        error instanceof AccountError &&
        ["sign_in_required", "verify_required"].includes(error.code)
      ) {
        await cache.cancelQueries({ queryKey: key });
        cache.removeQueries({ queryKey: key });
        await account.refresh();
      }
      throw error;
    }
  }
  return { account, scope, key, enabled, change };
}

export function useRules() {
  const access = useAlertAccess();
  const query = useQuery({
    queryKey: [...access.key, "rules"],
    queryFn: ({ signal }) => readAlerts(signal),
    enabled: access.enabled,
    gcTime: 0,
  });
  return { ...access, query };
}

export function conditionText(rule: RuleCondition & { currency: string }) {
  if (rule.kind === "price")
    return `Price crosses to or ${rule.direction} ${rule.currency} ${rule.threshold}`;
  return `1D movement crosses to ${rule.direction === "above" ? "+" : "−"}${rule.threshold}% or ${rule.direction === "above" ? "higher" : "lower"}`;
}

export function formatStamp(value: string, zone: string) {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: zone,
    timeZoneName: "short",
  }).format(new Date(value));
}

export function AlertDialog({
  initial,
  rule,
  markets,
  disabled = false,
  complete,
}: {
  initial?: Listing;
  rule?: Alert;
  markets: Market[];
  disabled?: boolean;
  complete?: (text: string) => void;
}) {
  const { change } = useAlertAccess();
  return (
    <Dialog
      title={rule ? "Edit alert" : "Create alert"}
      trigger={rule ? "Edit" : "Create alert"}
      triggerLabel={
        rule
          ? `Edit alert for ${rule.listing?.symbol ?? "unavailable listing"}`
          : undefined
      }
      primary={!rule}
      disabled={disabled}
    >
      {(close) => (
        <RuleForm
          rule={rule}
          initial={initial ?? rule?.listing ?? undefined}
          markets={markets}
          close={close}
          save={async (condition, listing) => {
            if (rule) {
              await change((csrf) => updateAlert(csrf, rule.id, { condition }));
            } else {
              if (!listing) throw new Error("Choose a listing.");
              await change((csrf) =>
                createAlert(csrf, {
                  ...condition,
                  market: listing.market,
                  instrument_id: listing.instrument_id,
                }),
              );
            }
            complete?.(rule ? "Alert updated." : "Alert created.");
            close();
          }}
        />
      )}
    </Dialog>
  );
}

function RuleForm({
  initial,
  rule,
  markets,
  close,
  save,
}: {
  initial?: Listing;
  rule?: Alert;
  markets: Market[];
  close: () => void;
  save: (condition: RuleCondition, listing?: Listing) => Promise<void>;
}) {
  const [selected, setSelected] = useState(initial);
  const [kind, setKind] = useState<RuleCondition["kind"]>(
    rule?.kind ?? "price",
  );
  const [direction, setDirection] = useState<RuleCondition["direction"]>(
    rule?.direction ?? "above",
  );
  const [threshold, setThreshold] = useState(rule?.threshold ?? "");
  const action = useAction();
  const valid =
    /^\d{1,20}(\.\d{1,8})?$/.test(threshold) &&
    Number(threshold) > 0 &&
    !(kind === "movement" && direction === "below" && Number(threshold) > 100);
  const eligible = Boolean(selected && markets.includes(selected.market));
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (valid && eligible && !action.busy)
          void action.run(() => save({ kind, direction, threshold }, selected));
      }}
    >
      <div className="space-y-2">
        <p className="text-sm font-medium">Company</p>
        {selected && (
          <p className="panel p-3 text-sm">
            {selected.issuer_name} ({selected.symbol} ·{" "}
            {exchangeNames[selected.exchange_mic]} · {selected.currency})
          </p>
        )}
        {!rule && (
          <ComparisonPicker
            selected={[]}
            market={selected?.market ?? "US"}
            choose={setSelected}
            watchlist
          />
        )}
        {selected && !eligible && (
          <p className="secondary-text text-sm">
            Monitoring is unavailable for this listing.
          </p>
        )}
      </div>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Alert type</legend>
        <div className="flex flex-wrap gap-2">
          {(["price", "movement"] as const).map((value) => (
            <button
              type="button"
              key={value}
              className="control company-selection"
              data-variant={kind === value ? "primary" : undefined}
              aria-pressed={kind === value}
              onClick={() => setKind(value)}
            >
              {value === "price"
                ? "Price threshold"
                : "Percentage movement (1D)"}
            </button>
          ))}
        </div>
      </fieldset>
      <label className="block text-sm font-medium">
        Condition
        <select
          className="field mt-2"
          value={direction}
          onChange={(e) =>
            setDirection(e.target.value === "below" ? "below" : "above")
          }
        >
          <option value="above">
            {kind === "price" ? "Crosses to or above" : "Rises to or above"}
          </option>
          <option value="below">
            {kind === "price" ? "Crosses to or below" : "Falls to or below"}
          </option>
        </select>
      </label>
      <Field
        label={
          kind === "price"
            ? `Price (${selected?.currency ?? "listing currency"})`
            : "Movement (%)"
        }
        type="text"
        inputMode="decimal"
        value={threshold}
        onChange={(e) => setThreshold(e.target.value)}
        required
        maxLength={29}
        aria-invalid={threshold.length > 0 && !valid}
      />
      {threshold && !valid && (
        <p className="text-sm text-[var(--error)]">
          Enter a positive decimal amount
          {kind === "movement" && direction === "below" ? " up to 100" : ""}.
        </p>
      )}
      <p className="secondary-text text-sm">
        Synthetic example · Simulated end-of-day updates. The first eligible
        observation establishes a baseline. Notifies on crossing and re-arms
        after returning to the opposite side.
      </p>
      <p className="secondary-text text-xs">
        Earnings, dividend and filing reminders require qualified coverage.
      </p>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="control" onClick={close}>
          Cancel
        </button>
        <Submit busy={action.busy} disabled={!valid || !eligible}>
          Save alert
        </Submit>
      </div>
    </form>
  );
}

export function AlertEntry({ listing }: { listing: Listing }) {
  const { account, query, enabled } = useRules();
  const [message, setMessage] = useState("");
  if (!account.data?.account?.verified)
    return (
      <Link className="control" href="/watchlists?view=alerts">
        Create alert
      </Link>
    );
  const markets = query.isSuccess ? query.data.eligible_markets : [];
  return (
    <div className="space-y-1">
      <AlertDialog
        initial={listing}
        markets={markets}
        disabled={!enabled || !markets.includes(listing.market)}
        complete={setMessage}
      />
      {query.isSuccess && !markets.includes(listing.market) && (
        <p className="secondary-text text-xs">Monitoring unavailable</p>
      )}
      <Feedback>{message}</Feedback>
    </div>
  );
}

export function NotificationEntry() {
  const { enabled, key } = useAlertAccess();
  const inbox = useQuery({
    queryKey: [...key, "unread-count"],
    queryFn: ({ signal }) => readInbox(false, null, signal, 1),
    enabled,
    gcTime: 0,
  });
  if (!enabled) return null;
  const count =
    inbox.isSuccess && !inbox.isFetching ? inbox.data.unread_count : 0;
  return (
    <Link
      className="control"
      href="/notifications"
      aria-label={count ? `Notifications, ${count} unread` : "Notifications"}
    >
      <svg
        aria-hidden="true"
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
      >
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" />
      </svg>
      {count > 0 && (
        <span className="text-xs">{count > 99 ? "99+" : count}</span>
      )}
    </Link>
  );
}

"use client";

import { useId, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import {
  Dialog,
  Feedback,
  Field,
  Submit,
  useAction,
} from "@/components/account/controls";
import { signInFor } from "@/lib/account-navigation";
import { AccountError } from "@/lib/api/account";
import type { Listing } from "@/lib/api/catalog";
import { exchangeNames } from "@/lib/market";
import {
  addWatchlistMember,
  createWatchlist,
  readWatchlist,
  readWatchlists,
  type WatchlistSummary,
} from "@/lib/api/watchlists";

export function useWatchlistAccess() {
  const account = useAccount(true);
  const scope = account.data?.session_scope;
  const cache = useQueryClient();
  const key = ["account", "watchlists", scope] as const;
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

export function WatchlistNameDialog({
  title,
  trigger,
  name = "",
  primary = false,
  disabled = false,
  save,
}: {
  title: string;
  trigger: string;
  name?: string;
  primary?: boolean;
  disabled?: boolean;
  save: (name: string) => Promise<unknown>;
}) {
  return (
    <Dialog
      title={title}
      trigger={trigger}
      primary={primary}
      disabled={disabled}
    >
      {(close) => (
        <NameForm
          initial={name}
          save={async (name) => {
            await save(name);
            close();
          }}
          close={close}
        />
      )}
    </Dialog>
  );
}

function NameForm({
  initial,
  save,
  close,
}: {
  initial: string;
  save: (value: string) => Promise<unknown>;
  close: () => void;
}) {
  const [name, setName] = useState(initial);
  const action = useAction();
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!action.busy)
          void action.run(async () => {
            await save(name.trim());
          });
      }}
    >
      <Field
        label="Watchlist name"
        value={name}
        onChange={(event) => setName(event.target.value)}
        required
        maxLength={60}
      />
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="control" onClick={close}>
          Cancel
        </button>
        <Submit busy={action.busy} disabled={!name.trim()}>
          Save
        </Submit>
      </div>
    </form>
  );
}

export function WatchlistConfirm({
  title,
  trigger,
  triggerLabel,
  description,
  actionLabel,
  confirm,
}: {
  title: string;
  trigger: string;
  triggerLabel?: string;
  description: string;
  actionLabel: string;
  confirm: () => Promise<unknown>;
}) {
  return (
    <Dialog title={title} trigger={trigger} triggerLabel={triggerLabel}>
      {(close) => (
        <ConfirmForm
          description={description}
          actionLabel={actionLabel}
          close={close}
          confirm={confirm}
        />
      )}
    </Dialog>
  );
}

export function ConfirmForm({
  description,
  actionLabel,
  close,
  confirm,
}: {
  description: string;
  actionLabel: string;
  close: () => void;
  confirm: () => Promise<unknown>;
}) {
  const action = useAction();
  return (
    <div className="space-y-3">
      <p className="text-sm wrap-anywhere">{description}</p>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="control" onClick={close}>
          Cancel
        </button>
        <button
          type="button"
          className="control"
          data-variant="danger"
          disabled={action.busy}
          onClick={() =>
            void action.run(async () => {
              await confirm();
              close();
            })
          }
        >
          {action.busy ? "Please wait…" : actionLabel}
        </button>
      </div>
    </div>
  );
}

export function AddToWatchlist({
  listing,
  inResults = false,
}: {
  listing: Listing;
  inResults?: boolean;
}) {
  const context = useAccount()?.data;
  if (!context?.fixtures) return null;
  const action = (
    <Dialog
      title="Add to watchlist"
      trigger="Add to watchlist"
      triggerLabel={`Add to watchlist: ${listing.issuer_name} (${listing.symbol}, ${exchangeNames[listing.exchange_mic]})`}
    >
      {(close) => (
        <ContextualAdd
          key={context.session_scope ?? "guest"}
          listing={listing}
          close={close}
        />
      )}
    </Dialog>
  );
  return inResults ? <div className="px-4 pb-2">{action}</div> : action;
}

function ContextualAdd({
  listing,
  close,
}: {
  listing: Listing;
  close: () => void;
}) {
  const { account, enabled, key, change } = useWatchlistAccess();
  const query = useQuery({
    queryKey: [...key, "lists"],
    queryFn: ({ signal }) => readWatchlists(signal),
    enabled,
    gcTime: 0,
  });
  const [choice, setChoice] = useState("");
  const [name, setName] = useState("");
  const [message, setMessage] = useState("");
  const selectId = useId();
  const action = useAction();
  const lists = query.isSuccess ? query.data : [];
  const selected =
    choice === "new"
      ? "new"
      : (lists.find((row) => row.id === choice)?.id ?? lists[0]?.id ?? "new");
  const membership = useQuery({
    queryKey: [...key, "list", selected],
    queryFn: ({ signal }) => readWatchlist(selected, signal),
    enabled: enabled && selected !== "new" && lists.length > 0,
    gcTime: 0,
  });
  const already =
    membership.isSuccess &&
    !membership.isFetching &&
    membership.data.items.some(
      (item) => item.instrument_id === listing.instrument_id,
    );
  if (!enabled)
    return (
      <>
        <p>
          {account.data?.account
            ? "Verify your email to manage private watchlists."
            : "Sign in to add companies to watchlists."}
        </p>
        <Link
          className="control"
          data-variant="primary"
          href={
            account.data?.account ? "/account/verify" : signInFor("/watchlists")
          }
        >
          {account.data?.account ? "Verify email" : "Sign in"}
        </Link>
      </>
    );
  if (query.isError)
    return (
      <>
        <p role="alert">Couldn’t load watchlists.</p>
        <button className="control" onClick={() => void query.refetch()}>
          Retry
        </button>
      </>
    );
  if (query.isPending) return <p role="status">Loading watchlists…</p>;
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (action.busy || already) return;
        void action.run(async () => {
          let id = selected;
          if (id === "new") {
            const created: WatchlistSummary = await change((csrf) =>
              createWatchlist(csrf, name),
            );
            id = created.id;
            setChoice(id);
            setName("");
          }
          await change((csrf) => addWatchlistMember(csrf, id, listing));
          setMessage("Company added to watchlist.");
        });
      }}
    >
      <p className="font-medium">
        {listing.issuer_name} · {listing.symbol}
      </p>
      <label htmlFor={selectId} className="block text-sm font-medium">
        Choose watchlist
      </label>
      <select
        id={selectId}
        className="field"
        value={selected}
        onChange={(event) => {
          setChoice(event.target.value);
          setMessage("");
        }}
      >
        {lists.map((row) => (
          <option key={row.id} value={row.id}>
            {row.name}
          </option>
        ))}
        <option value="new">Create a watchlist</option>
      </select>
      {selected === "new" && (
        <Field
          label="Watchlist name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          required
          maxLength={60}
        />
      )}
      {already && !message && (
        <p role="status" className="secondary-text text-sm">
          Already added to this watchlist.
        </p>
      )}
      <Feedback error>{action.error}</Feedback>
      <Feedback>{message}</Feedback>
      <div className="flex justify-end gap-2">
        <button className="control" type="button" onClick={close}>
          {message ? "Done" : "Cancel"}
        </button>
        <Submit
          busy={action.busy}
          disabled={
            already ||
            (selected === "new" && !name.trim()) ||
            (selected !== "new" && membership.isFetching)
          }
        >
          Add
        </Submit>
      </div>
    </form>
  );
}

"use client";

import { useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import { signInFor } from "@/lib/account-navigation";
import { errorMessage, readSavedScreens } from "@/lib/api/account";
import { screenerHref, type ScreenSpec } from "@/lib/screener";

export function ScreenerSave({
  spec,
  summary,
  apply,
  canSave,
}: {
  spec: ScreenSpec;
  summary: string;
  apply: (spec: ScreenSpec) => void;
  canSave: boolean;
}) {
  const account = useAccount(true);
  const context = account.data;
  const scope = context?.session_scope;
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const busy = useRef(false);
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [showSaved, setShowSaved] = useState(false);
  const list = useQuery({
    queryKey: ["account", "saved-screens", scope],
    queryFn: ({ signal }) => readSavedScreens(signal),
    enabled: Boolean(scope && context?.account?.verified && open && showSaved),
    gcTime: 0,
  });

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current || !canSave) return;
    if (!title.trim()) {
      setError("Enter a name for this screen.");
      return;
    }
    busy.current = true;
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await account.mutate("/research/saved-screens", {
        title: title.trim(),
        spec,
      });
      setMessage("Screen saved.");
      setTitle("");
      if (showSaved) await list.refetch();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className="control whitespace-nowrap"
        aria-haspopup="dialog"
        ref={trigger}
        onClick={() => {
          setMessage("");
          setOpen(true);
          dialog.current?.showModal();
        }}
      >
        Save screen
      </button>
      <dialog
        ref={dialog}
        className="shell-dialog space-y-4"
        aria-labelledby="save-screen-heading"
        onClose={() => {
          setOpen(false);
          setShowSaved(false);
          setError("");
          trigger.current?.focus();
        }}
      >
        <div className="flex items-center justify-between gap-3">
          <h2 id="save-screen-heading">Save screen</h2>
          <button
            className="control"
            type="button"
            onClick={() => dialog.current?.close()}
          >
            Close
          </button>
        </div>
        <p className="secondary-text text-sm wrap-anywhere">{summary}</p>
        {account.failed || context?.fixtures === false ? (
          <p role="status">Account services are unavailable.</p>
        ) : !context ? (
          <p role="status">Checking account…</p>
        ) : !context.account?.verified ? (
          <>
            <p>
              {context.account
                ? "Verify your email to save screens."
                : "Sign in to save screens."}
            </p>
            <Link
              className="control"
              data-variant="primary"
              href={
                context.account
                  ? "/account/verify"
                  : signInFor(screenerHref(spec))
              }
            >
              {context.account ? "Verify email" : "Sign in"}
            </Link>
          </>
        ) : (
          <>
            {canSave && (
              <form
                className="space-y-3"
                onSubmit={(event) => void save(event)}
              >
                <label
                  htmlFor="saved-screen-name"
                  className="block text-sm font-medium"
                >
                  Screen name
                </label>
                <input
                  id="saved-screen-name"
                  className="field"
                  maxLength={80}
                  required
                  value={title}
                  aria-describedby={error ? "save-screen-error" : undefined}
                  onChange={(event) => {
                    setTitle(event.target.value);
                    setError("");
                  }}
                />
                {error && (
                  <p
                    id="save-screen-error"
                    role="alert"
                    className="text-sm text-[var(--error)]"
                  >
                    {error}
                  </p>
                )}
                <button
                  type="submit"
                  className="control"
                  data-variant="primary"
                  disabled={saving}
                >
                  {saving ? "Saving…" : "Save"}
                </button>
              </form>
            )}
            {!canSave && (
              <p className="secondary-text text-sm">
                Load an available screen before saving it.
              </p>
            )}
            <button
              type="button"
              className="control"
              aria-expanded={showSaved}
              onClick={() => setShowSaved(!showSaved)}
            >
              Saved screens
            </button>
            {showSaved && (
              <div className="space-y-2">
                {list.isFetching ? (
                  <p role="status">Loading saved screens…</p>
                ) : list.isError ? (
                  <button
                    type="button"
                    className="control"
                    onClick={() => void list.refetch()}
                  >
                    Retry saved screens
                  </button>
                ) : list.data?.length ? (
                  <ul className="space-y-2">
                    {list.data.map((item) => (
                      <li key={item.id}>
                        <button
                          type="button"
                          className="control justify-start text-left wrap-anywhere"
                          onClick={() => {
                            apply(item.spec);
                            dialog.current?.close();
                          }}
                        >
                          {item.title} · {item.spec.market}
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="secondary-text text-sm">
                    No saved screens yet.
                  </p>
                )}
              </div>
            )}
          </>
        )}
        <p role="status" className="text-sm text-[var(--success)]">
          {message}
        </p>
      </dialog>
    </>
  );
}

"use client";

import { useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import { signInFor } from "@/lib/account-navigation";
import { errorMessage, readSavedScreens } from "@/lib/api/account";
import { screenerHref, type ScreenSpec } from "@/lib/screener";

export function ResearchSave<Spec>({
  spec,
  summary,
  apply,
  canSave,
  kind,
  href,
  load,
  persist,
  describe,
}: {
  spec: Spec;
  summary: string;
  apply: (spec: Spec) => void;
  canSave: boolean;
  kind: "screen" | "comparison";
  href: string;
  load: (
    signal?: AbortSignal,
  ) => Promise<{ id: string; title: string; spec: Spec }[]>;
  persist: (title: string, spec: Spec) => Promise<unknown>;
  describe: (spec: Spec) => string;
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
  const heading = `Save ${kind}`;
  const kindName = kind === "screen" ? "Screen" : "Comparison";
  const list = useQuery({
    queryKey: ["account", `saved-${kind}s`, scope],
    queryFn: ({ signal }) => load(signal),
    enabled: Boolean(scope && context?.account?.verified && open && showSaved),
    gcTime: 0,
  });

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current || !canSave) return;
    if (!title.trim()) {
      setError(`Enter a name for this ${kind}.`);
      return;
    }
    busy.current = true;
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await persist(title.trim(), spec);
      setMessage(`${kindName} saved.`);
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
        {heading}
      </button>
      <dialog
        ref={dialog}
        className="shell-dialog space-y-4"
        aria-labelledby={`save-${kind}-heading`}
        onClose={() => {
          setOpen(false);
          setShowSaved(false);
          setError("");
          trigger.current?.focus();
        }}
      >
        <div className="flex items-center justify-between gap-3">
          <h2 id={`save-${kind}-heading`}>{heading}</h2>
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
                ? `Verify your email to save ${kind}s.`
                : `Sign in to save ${kind}s.`}
            </p>
            <Link
              className="control"
              data-variant="primary"
              href={context.account ? "/account/verify" : signInFor(href)}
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
                  htmlFor={`saved-${kind}-name`}
                  className="block text-sm font-medium"
                >
                  {kindName} name
                </label>
                <input
                  id={`saved-${kind}-name`}
                  className="field"
                  maxLength={80}
                  required
                  value={title}
                  aria-describedby={error ? `save-${kind}-error` : undefined}
                  onChange={(event) => {
                    setTitle(event.target.value);
                    setError("");
                  }}
                />
                {error && (
                  <p
                    id={`save-${kind}-error`}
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
                Load an available {kind} before saving it.
              </p>
            )}
            <button
              type="button"
              className="control"
              aria-expanded={showSaved}
              onClick={() => setShowSaved(!showSaved)}
            >
              Saved {kind}s
            </button>
            {showSaved && (
              <div className="space-y-2">
                {list.isFetching ? (
                  <p role="status">Loading saved {kind}s…</p>
                ) : list.isError ? (
                  <button
                    type="button"
                    className="control"
                    onClick={() => void list.refetch()}
                  >
                    Retry saved {kind}s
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
                          {item.title} · {describe(item.spec)}
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="secondary-text text-sm">
                    No saved {kind}s yet.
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

export function ScreenerSave(props: {
  spec: ScreenSpec;
  summary: string;
  apply: (spec: ScreenSpec) => void;
  canSave: boolean;
}) {
  const account = useAccount(true);
  return (
    <ResearchSave
      {...props}
      kind="screen"
      href={screenerHref(props.spec)}
      load={readSavedScreens}
      persist={(title, spec) =>
        account.mutate("/research/saved-screens", { title, spec })
      }
      describe={(spec) => spec.market}
    />
  );
}

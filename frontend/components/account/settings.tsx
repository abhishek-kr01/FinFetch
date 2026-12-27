"use client";

import Link from "next/link";
import { useState, type FormEvent, type ReactNode } from "react";
import { AppShell } from "@/components/app-shell";
import { useAccount, useAccountSessions } from "@/components/account/provider";
import {
  Dialog,
  Feedback,
  Field,
  PasswordField,
  Submit,
  useAction,
} from "@/components/account/controls";
import { ThemeOptions, selectTheme } from "@/components/theme-options";
import { signInFor } from "@/lib/account-navigation";
import { errorMessage, type AccountProfile } from "@/lib/api/account";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel min-w-0 space-y-4 p-4 sm:p-6">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

const leave = (path = "/") => window.location.assign(path);

export function AccountSettings({
  confirmDeletion,
  linked,
  googleFailed,
}: {
  confirmDeletion: boolean;
  linked: boolean;
  googleFailed: boolean;
}) {
  const auth = useAccount(true);
  const account = auth.data?.account;
  return (
    <AppShell title="Settings" destination="/settings">
      <div className="max-w-3xl space-y-4">
        {auth.failed ? (
          <Section title="Settings unavailable">
            <Feedback error>Couldn’t load account settings.</Feedback>
            <button
              type="button"
              className="control"
              onClick={() => void auth.refresh()}
            >
              Retry
            </button>
          </Section>
        ) : !auth.data ? (
          <p role="status">Loading settings…</p>
        ) : !account?.verified ? (
          <Section
            title={account ? "Verify your email" : "Sign in to open Settings"}
          >
            <Link
              className="control"
              data-variant="primary"
              href={
                account
                  ? "/account/verify?next=%2Fsettings"
                  : signInFor("/settings")
              }
            >
              {account ? "Verify email" : "Sign in"}
            </Link>
          </Section>
        ) : (
          <>
            {googleFailed && (
              <Feedback error>
                Google verification did not complete. Try again.
              </Feedback>
            )}
            {linked && account.google_linked && (
              <Feedback>
                {auth.data?.fixtures
                  ? "Google test identity linked."
                  : "Google account linked."}
              </Feedback>
            )}
            <ProfileForm key={account.email} account={account} />
            <Security account={account} />
            <Sessions />
            <Privacy account={account} confirmDeletion={confirmDeletion} />
          </>
        )}
      </div>
    </AppShell>
  );
}

function ProfileForm({ account }: { account: AccountProfile }) {
  const auth = useAccount(true);
  const save = useAction();
  const [name, setName] = useState(account.name);
  const [theme, setTheme] = useState(account.theme);
  const [alerts, setAlerts] = useState(account.email_alerts);
  const [saved, setSaved] = useState(false);
  const dirty =
    name !== account.name ||
    theme !== account.theme ||
    alerts !== account.email_alerts;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaved(false);
    await save.run(async () => {
      await auth.mutate("/me", { name, theme, email_alerts: alerts }, "PATCH");
      selectTheme(theme);
      await auth.refresh();
      setSaved(true);
    });
  }

  return (
    <Section title="Profile and preferences">
      <form className="space-y-4" onSubmit={submit}>
        <Field
          label="Display name"
          name="name"
          value={name}
          required
          maxLength={100}
          autoComplete="name"
          onChange={(event) => {
            setName(event.target.value);
            setSaved(false);
          }}
        />
        <div className="text-sm wrap-anywhere">
          <p className="font-medium">Email</p>
          <p>
            {account.email} <span className="secondary-text">· Verified</span>
          </p>
        </div>
        <div className="max-w-xs">
          <ThemeOptions
            value={theme}
            onChange={(value) => {
              setTheme(value);
              setSaved(false);
            }}
          />
        </div>
        <div className="space-y-2">
          <label className="inline-flex min-h-11 items-center gap-2">
            <input
              type="checkbox"
              checked={alerts}
              aria-describedby="alert-preference-description"
              onChange={(event) => {
                setAlerts(event.target.checked);
                setSaved(false);
              }}
            />
            Watchlist alert emails
          </label>
          <p
            id="alert-preference-description"
            className="secondary-text text-sm"
          >
            FinFetch will use this preference when alert delivery is available.
          </p>
        </div>
        <Feedback error>{save.error}</Feedback>
        {saved ? (
          <Feedback>Preferences saved.</Feedback>
        ) : (
          dirty && <p className="secondary-text text-sm">Unsaved changes</p>
        )}
        <Submit busy={save.busy} disabled={!dirty || saved}>
          Save changes
        </Submit>
      </form>
    </Section>
  );
}

function Security({ account }: { account: AccountProfile }) {
  const auth = useAccount(true);
  const fixture = auth.data?.fixtures;
  return (
    <Section title="Security">
      {account.has_password ? (
        <Dialog title="Change password" trigger="Change password">
          {(close) => <PasswordChange close={close} />}
        </Dialog>
      ) : (
        <p className="secondary-text">
          Signed in with Google. Passwords are managed by the identity provider.
        </p>
      )}
      {account.google_linked ? (
        <p className="secondary-text">
          {fixture ? "Google test identity linked." : "Google account linked."}
        </p>
      ) : (
        (fixture || auth.data?.google_oauth) && (
          <Dialog
            title={
              fixture ? "Link Google test identity" : "Link Google account"
            }
            trigger="Link Google"
          >
            {(close) => <StartGoogle intent="link" close={close} />}
          </Dialog>
        )
      )}
    </Section>
  );
}

function PasswordChange({ close }: { close: () => void }) {
  const auth = useAccount(true);
  const action = useAction();
  const [done, setDone] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (data.get("password") !== data.get("confirm")) {
      action.setError("The new passwords must match.");
      return;
    }
    await action.run(async () => {
      await auth.mutate("/me/password", {
        password: data.get("password"),
        current_password: data.get("current"),
      });
      setDone(true);
      await auth.refresh();
    });
  }
  return done ? (
    <>
      <Feedback>
        Password changed. Your other sessions were signed out.
      </Feedback>
      <button
        className="control"
        type="button"
        onClick={() => leave("/settings")}
      >
        Done
      </button>
    </>
  ) : (
    <form className="space-y-4" onSubmit={submit}>
      <PasswordField
        label="Current password"
        name="current"
        autoComplete="current-password"
      />
      <PasswordField
        label="New password"
        name="password"
        autoComplete="new-password"
        minLength={15}
      />
      <PasswordField
        label="Confirm new password"
        name="confirm"
        autoComplete="new-password"
        minLength={15}
      />
      <p className="secondary-text text-sm">
        Use at least 15 characters. This will sign out your other sessions.
      </p>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap gap-2">
        <Submit busy={action.busy} disabled={action.seconds > 0}>
          Update password
        </Submit>
        <button className="control" type="button" onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function StartGoogle({
  intent,
  close,
}: {
  intent: "link" | "delete";
  close: () => void;
}) {
  const auth = useAccount(true);
  const action = useAction();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    await action.run(async () => {
      const { state, authorization_url } = await auth.mutate(
        "/auth/google/start",
        {
          intent,
          password: intent === "link" ? data.get("password") : undefined,
        },
      );
      leave(
        authorization_url ?? `/account/google?intent=${intent}#state=${state}`,
      );
    });
  }
  return (
    <form className="space-y-4" onSubmit={submit}>
      <p className="secondary-text">
        {intent === "link"
          ? "Confirm your password, then choose the Google account matching your FinFetch email."
          : "Confirm your identity with the Google account linked to FinFetch."}
      </p>
      {intent === "link" && (
        <PasswordField name="password" autoComplete="current-password" />
      )}
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap gap-2">
        <Submit busy={action.busy} disabled={action.seconds > 0}>
          {auth.data?.fixtures
            ? "Continue with Google test"
            : "Continue with Google"}
        </Submit>
        <button className="control" type="button" onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Sessions() {
  const auth = useAccount(true);
  const query = useAccountSessions();
  const items = query.isError ? undefined : query.data;
  const loadError = query.isError ? errorMessage(query.error) : "";
  const action = useAction();
  const [notice, setNotice] = useState("");
  return (
    <Section title="Active sessions">
      <Feedback error>{loadError || action.error}</Feedback>
      <Feedback>{notice}</Feedback>
      {!items && !loadError && <p role="status">Loading sessions…</p>}
      {loadError && (
        <button
          type="button"
          className="control"
          onClick={() => void query.refetch()}
        >
          Retry
        </button>
      )}
      {items && (
        <ul className="space-y-3">
          {items.map((item) => (
            <li
              key={item.id}
              className="shell-divider flex flex-wrap items-center justify-between gap-2 border-b pb-2"
            >
              <div>
                <p className="font-medium">
                  {item.current ? "This device" : "Other session"}
                </p>
                <p className="secondary-text text-sm">
                  Last active{" "}
                  <time dateTime={item.last_active}>
                    {new Date(item.last_active).toLocaleString()}
                  </time>
                </p>
              </div>
              {!item.current && (
                <button
                  type="button"
                  className="control"
                  disabled={action.busy}
                  aria-label={`Revoke session last active ${new Date(item.last_active).toLocaleString()}`}
                  onClick={() => {
                    void action.run(async () => {
                      await auth.mutate(
                        `/me/sessions/${item.id}`,
                        undefined,
                        "DELETE",
                      );
                      setNotice("Session revoked.");
                      await query.refetch();
                    });
                  }}
                >
                  Revoke session
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {items && !items.some((item) => !item.current) && (
        <p className="secondary-text">No other active sessions.</p>
      )}
      <Dialog title="Sign out everywhere?" trigger="Sign out everywhere">
        {(close) => <EndSessions close={close} />}
      </Dialog>
    </Section>
  );
}

function EndSessions({ close }: { close: () => void }) {
  const auth = useAccount(true);
  const action = useAction();
  return (
    <>
      <p>
        This ends all sessions, including this one. You’ll need to sign in
        again.
      </p>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap gap-2">
        <button className="control" type="button" onClick={close}>
          Cancel
        </button>
        <button
          className="control"
          data-variant="primary"
          type="button"
          disabled={action.busy}
          onClick={() => {
            void action.run(async () => {
              await auth.mutate("/auth/logout-all");
              leave();
            });
          }}
        >
          {action.busy ? "Signing out…" : "Sign out all"}
        </button>
      </div>
    </>
  );
}

function Privacy({
  account,
  confirmDeletion,
}: {
  account: AccountProfile;
  confirmDeletion: boolean;
}) {
  return (
    <Section title="Privacy">
      <p className="secondary-text">
        Deleting your account ends access and schedules cleanup of your account
        data.
      </p>
      {confirmDeletion && !account.has_password ? (
        <DeleteForm requiresPassword={false} close={() => leave("/settings")} />
      ) : (
        <Dialog title="Delete account" trigger="Delete account">
          {(close) =>
            account.has_password ? (
              <DeleteForm requiresPassword close={close} />
            ) : (
              <StartGoogle intent="delete" close={close} />
            )
          }
        </Dialog>
      )}
    </Section>
  );
}

function DeleteForm({
  requiresPassword,
  close,
}: {
  requiresPassword: boolean;
  close: () => void;
}) {
  const auth = useAccount(true);
  const action = useAction();
  const [confirmed, setConfirmed] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    await action.run(async () => {
      await auth.mutate(
        "/me",
        {
          confirm: confirmed,
          password: requiresPassword ? data.get("password") : undefined,
        },
        "DELETE",
      );
      leave("/account/deleted");
    });
  }
  return (
    <form className="space-y-4" onSubmit={submit}>
      {requiresPassword && (
        <PasswordField
          label="Current password"
          name="password"
          autoComplete="current-password"
        />
      )}
      <label className="inline-flex min-h-11 items-center gap-2">
        <input
          type="checkbox"
          required
          checked={confirmed}
          onChange={(event) => setConfirmed(event.target.checked)}
        />
        I confirm that I want to delete my account.
      </label>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap gap-2">
        <button className="control" type="button" onClick={close}>
          Cancel
        </button>
        <button
          className="control"
          data-variant="danger"
          type="submit"
          disabled={!confirmed || action.busy || action.seconds > 0}
        >
          {action.busy ? "Deleting…" : "Confirm deletion"}
        </button>
      </div>
    </form>
  );
}

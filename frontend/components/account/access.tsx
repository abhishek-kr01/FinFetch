"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useAccount } from "@/components/account/provider";
import {
  Feedback,
  Field,
  PasswordField,
  Submit,
  useAction,
} from "@/components/account/controls";
import { accountDestination, type AccountStep } from "@/lib/account-navigation";
import { AccountError, type AccountProfile } from "@/lib/api/account";

const titles: Record<AccountStep, string> = {
  "sign-in": "Sign in",
  create: "Create account",
  verify: "Verify your email",
  forgot: "Forgot your password?",
  reset: "Choose a new password",
  google: "Google sign-in fixture",
  welcome: "Welcome to FinFetch",
  deleted: "Account access ended",
};

function go(path: string) {
  window.location.assign(path);
}

function value(form: FormData, name: string): string {
  return String(form.get(name) ?? "");
}

export function AccountAccess({ step }: { step: AccountStep }) {
  const auth = useAccount(true);
  const action = useAction();
  const [fragment, setFragment] = useState("");
  const [destination, setDestination] = useState("/");
  const [notice, setNotice] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const [googleRejected, setGoogleRejected] = useState(false);
  const [linkRejected, setLinkRejected] = useState(false);
  const [googleIntent, setGoogleIntent] = useState("sign-in");
  const user = auth.data?.account;
  const emailEnabled = auth.data?.fixtures || auth.data?.email_auth;
  const googleEnabled = auth.data?.fixtures || auth.data?.google_oauth;
  const disabled =
    !(step === "welcome" ? auth.data?.csrf : emailEnabled) ||
    action.seconds > 0;
  const needsEmail =
    step === "sign-in" ||
    step === "create" ||
    step === "forgot" ||
    (step === "verify" && !fragment);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const url = new URL(window.location.href);
      const params = new URLSearchParams(url.hash.slice(1));
      const item = params.get(step === "google" ? "state" : "token");
      if (item) {
        setFragment(item);
        window.history.replaceState(
          window.history.state,
          "",
          url.pathname + url.search,
        );
      }
      setDestination(accountDestination(url.searchParams.get("next")));
      setGoogleIntent(url.searchParams.get("intent") ?? "sign-in");
      if (url.searchParams.get("notice") === "expired")
        setNotice("Your session expired. Sign in to continue.");
      if (url.searchParams.get("notice") === "reset")
        setNotice("Password updated. Sign in again.");
      if (url.searchParams.get("notice") === "verified")
        setNotice("Email verified. Sign in to continue.");
      if (url.searchParams.get("notice") === "cancelled")
        setNotice("Google sign-in was cancelled.");
      if (url.searchParams.get("notice") === "google_failed")
        setNotice("Google sign-in did not complete. Try again.");
      if (url.searchParams.get("notice") === "google_link_required")
        setNotice(
          "Sign in with your existing method, then link Google in Settings.",
        );
    }, 0);
    return () => window.clearTimeout(timer);
  }, [step]);

  useEffect(() => {
    if (step === "welcome" && user?.verified && !user.welcome_pending) {
      go(
        accountDestination(
          new URLSearchParams(window.location.search).get("next"),
        ),
      );
    }
  }, [step, user?.verified, user?.welcome_pending]);

  const redirectAfterSignIn = (profile: AccountProfile) => {
    if (!profile.verified)
      return go(`/account/verify?next=${encodeURIComponent(destination)}`);
    if (profile.welcome_pending)
      return go(`/account/welcome?next=${encodeURIComponent(destination)}`);
    go(destination);
  };

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = value(form, "email");
    const password = value(form, "password");
    if (step === "reset" && password !== value(form, "confirm")) {
      action.setError("The new passwords must match.");
      return;
    }

    await action.run(async () => {
      if (step === "sign-in") {
        redirectAfterSignIn(
          await auth.mutate("/auth/login", { email, password }),
        );
      } else if (step === "create") {
        await auth.mutate("/auth/register", {
          email,
          password,
          name: value(form, "name"),
        });
        setAcknowledged(true);
      } else if (step === "forgot") {
        await auth.mutate("/auth/forgot", { email });
        setAcknowledged(true);
      } else if (step === "verify" && !fragment) {
        await auth.mutate("/auth/resend-verification", { email });
        setAcknowledged(true);
      } else if (step === "verify" || step === "reset") {
        try {
          if (step === "verify") {
            const result = await auth.mutate("/auth/verify", {
              token: fragment,
            });
            go(
              result.signed_in
                ? `/account/welcome?next=${encodeURIComponent(destination)}`
                : `/account/sign-in?notice=verified&next=${encodeURIComponent(destination)}`,
            );
          } else {
            await auth.mutate("/auth/reset", { token: fragment, password });
            go("/account/sign-in?notice=reset");
          }
        } catch (error) {
          if (error instanceof AccountError && error.code === "invalid_link")
            setLinkRejected(true);
          throw error;
        }
      } else if (step === "welcome") {
        await auth.mutate("/me/welcome");
        go(destination);
      }
    });
  }

  function startGoogle() {
    void action.run(async () => {
      const { state, authorization_url } = await auth.mutate(
        "/auth/google/start",
        {
          intent: "sign-in",
          next_path: destination,
        },
      );
      go(
        authorization_url ??
          `/account/google?next=${encodeURIComponent(destination)}#state=${state}`,
      );
    });
  }

  async function authorizeGoogle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = value(new FormData(event.currentTarget), "email");
    await action.run(async () => {
      try {
        const { code } = await auth.mutate("/auth/google/fixture/authorize", {
          state: fragment,
          email,
        });
        const { status } = await auth.mutate("/auth/google/callback", {
          state: fragment,
          code,
        });
        if (status === "linked") go("/settings?notice=linked");
        else if (status === "delete_confirm") go("/settings?confirm=delete");
        else go(`/account/welcome?next=${encodeURIComponent(destination)}`);
      } catch (error) {
        setGoogleRejected(true);
        throw error;
      }
    });
  }

  function openFixture() {
    void action.run(async () => {
      const purpose = step === "forgot" ? "reset" : "verify";
      const { link } = await auth.mutate(
        `/auth/fixture/message?purpose=${purpose}`,
      );
      if (link) {
        const [path, hash] = link.split("#");
        go(`${path}?next=${encodeURIComponent(destination)}#${hash}`);
      } else {
        setNotice("This browser has no local test message.");
      }
    });
  }

  const signIn = `/account/sign-in?next=${encodeURIComponent(destination)}`;
  const signInLink = (
    <Link className="account-link" href={signIn}>
      Back to Sign in
    </Link>
  );
  const showTokenForm =
    !linkRejected && (step !== "reset" || Boolean(fragment));

  return (
    <div className="min-h-dvh">
      <header className="shell-divider on-surface border-b px-4 py-2 sm:px-6">
        <Link
          className="inline-flex min-h-11 items-center rounded-lg text-xl font-semibold"
          href="/"
        >
          FinFetch
        </Link>
      </header>
      <main className="mx-auto w-full max-w-[29rem] p-4 sm:px-6 sm:py-12">
        <section
          aria-labelledby="access-title"
          className="panel space-y-4 p-4 sm:p-6"
        >
          <h1 id="access-title">{titles[step]}</h1>
          <Feedback error>{action.error}</Feedback>
          {!action.error && <Feedback>{notice}</Feedback>}
          {action.seconds > 0 && (
            <p className="secondary-text text-sm">
              Try again in {action.seconds}s.
            </p>
          )}
          {!auth.data && !auth.failed && step !== "deleted" && (
            <p role="status">Checking account services…</p>
          )}
          {(auth.failed || (auth.data && !auth.data.csrf)) &&
            step !== "deleted" && (
              <Feedback error>
                {step === "sign-in"
                  ? "Sign-in is unavailable."
                  : "Account services are unavailable."}
              </Feedback>
            )}
          {auth.failed && (
            <button
              type="button"
              className="control"
              onClick={() => void auth.refresh()}
            >
              Retry
            </button>
          )}
          {auth.data?.fixtures && step !== "deleted" && (
            <p className="secondary-text text-sm">
              Local test mode. Use an email ending in @example.test.
            </p>
          )}
          {step === "deleted" ? (
            <>
              <Feedback>Account access has ended. Cleanup is pending.</Feedback>
              <Link className="control" data-variant="primary" href="/">
                Back to Home
              </Link>
            </>
          ) : step === "google" ? (
            <>
              {!fragment || googleRejected ? (
                <Link
                  className="account-link"
                  href={googleIntent === "sign-in" ? signIn : "/settings"}
                >
                  {googleIntent === "sign-in"
                    ? "Back to Sign in"
                    : "Back to Settings"}
                </Link>
              ) : auth.data?.fixtures ? (
                <form className="space-y-4" onSubmit={authorizeGoogle}>
                  <p className="secondary-text text-sm">
                    Choose a synthetic Google identity for this test.
                  </p>
                  <Field
                    label="Google test email"
                    type="email"
                    name="email"
                    required
                    maxLength={254}
                    defaultValue={user?.email ?? "researcher@example.test"}
                  />
                  <div className="flex flex-wrap gap-2">
                    <Submit busy={action.busy} disabled={disabled}>
                      Continue
                    </Submit>
                    <button
                      type="button"
                      className="control"
                      disabled={action.busy}
                      onClick={() => {
                        void action.run(async () => {
                          await auth.mutate("/auth/google/fixture/cancel", {
                            state: fragment,
                          });
                          go(
                            googleIntent === "sign-in"
                              ? `${signIn}&notice=cancelled`
                              : "/settings",
                          );
                        });
                      }}
                    >
                      Cancel
                    </button>
                  </div>
                </form>
              ) : (
                signInLink
              )}
            </>
          ) : step === "welcome" ? (
            user?.verified && user.welcome_pending ? (
              <form className="space-y-4" onSubmit={submit}>
                <p className="secondary-text wrap-anywhere">
                  Explore companies, follow financial news, and keep your
                  research in one place.
                </p>
                <Submit busy={action.busy}>
                  Skip to {destination === "/" ? "Home" : "workspace"}
                </Submit>
              </form>
            ) : (
              !user && auth.data && signInLink
            )
          ) : (
            <>
              {step === "verify" && !fragment && (
                <p className="secondary-text">
                  Open the verification email to continue. Private research
                  remains locked until your email is verified.
                </p>
              )}
              {step === "verify" && fragment && !linkRejected && (
                <p className="secondary-text">
                  Confirm that you want to verify the email address associated
                  with this link.
                </p>
              )}
              {showTokenForm && (
                <form
                  key={
                    step +
                    (fragment ? "-link" : "") +
                    (step === "verify" ? (user?.email ?? "") : "")
                  }
                  className="space-y-4"
                  onSubmit={submit}
                >
                  {step === "create" && (
                    <Field
                      label="Full name"
                      name="name"
                      autoComplete="name"
                      required
                      maxLength={100}
                    />
                  )}
                  {needsEmail && (
                    <Field
                      label="Email"
                      type="email"
                      name="email"
                      required
                      maxLength={254}
                      autoComplete={step === "sign-in" ? "username" : "email"}
                      defaultValue={step === "verify" ? user?.email : undefined}
                    />
                  )}
                  {(step === "sign-in" ||
                    step === "create" ||
                    step === "reset") && (
                    <PasswordField
                      label={step === "reset" ? "New password" : "Password"}
                      name="password"
                      autoComplete={
                        step === "sign-in" ? "current-password" : "new-password"
                      }
                      minLength={step === "sign-in" ? undefined : 15}
                      aria-describedby={
                        step === "sign-in" ? undefined : "password-guidance"
                      }
                    />
                  )}
                  {(step === "create" || step === "reset") && (
                    <p
                      id="password-guidance"
                      className="secondary-text text-sm"
                    >
                      Use at least 15 characters.
                    </p>
                  )}
                  {step === "reset" && (
                    <PasswordField
                      label="Confirm new password"
                      name="confirm"
                      autoComplete="new-password"
                      minLength={15}
                    />
                  )}
                  <Submit busy={action.busy} disabled={disabled}>
                    {step === "verify"
                      ? fragment
                        ? "Verify email"
                        : "Resend verification email"
                      : step === "forgot"
                        ? "Send reset instructions"
                        : step === "reset"
                          ? "Update password"
                          : titles[step]}
                  </Submit>
                </form>
              )}
              {acknowledged && (
                <Feedback>
                  {step === "forgot"
                    ? "If an account matches this email, you’ll receive reset instructions."
                    : "If verification is needed, check your email for instructions."}
                </Feedback>
              )}
              {acknowledged && auth.data?.fixtures && (
                <button
                  className="control"
                  type="button"
                  disabled={action.busy}
                  onClick={openFixture}
                >
                  Open local test message
                </button>
              )}
              {step === "create" && acknowledged && (
                <Link className="account-link" href="/account/verify">
                  Request a fresh verification link
                </Link>
              )}
              {step === "verify" && linkRejected && (
                <Link className="account-link" href="/account/verify">
                  Request a fresh verification link
                </Link>
              )}
              {step === "reset" && !showTokenForm && (
                <Link className="account-link" href="/account/forgot">
                  Request a new reset link
                </Link>
              )}
              {step === "sign-in" ? (
                <div className="flex flex-col items-start gap-2">
                  <button
                    className="control"
                    type="button"
                    disabled={
                      !googleEnabled || action.seconds > 0 || action.busy
                    }
                    onClick={startGoogle}
                  >
                    {auth.data?.fixtures
                      ? "Continue with Google (local test)"
                      : "Continue with Google"}
                  </button>
                  <Link className="account-link" href="/account/forgot">
                    Forgot password?
                  </Link>
                  <Link className="account-link" href="/account/create">
                    Create account
                  </Link>
                </div>
              ) : (
                <div>{signInLink}</div>
              )}
            </>
          )}
        </section>
      </main>
    </div>
  );
}

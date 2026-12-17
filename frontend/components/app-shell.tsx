"use client";

import Link from "next/link";
import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { PageState } from "@/components/page-state";
import {
  ShellNavigation,
  type Destination,
} from "@/components/shell-navigation";
import { ThemeOptions } from "@/components/theme-options";
import { useAccount } from "@/components/account/provider";
import { Feedback, useAction } from "@/components/account/controls";
import { signInFor } from "@/lib/account-navigation";

type Panel = "menu" | "search" | "account";
type OpenSearch = (trigger: HTMLButtonElement) => void;
const SearchEntry = createContext<OpenSearch | null>(null);
const homeOnly: readonly Destination[] = ["home"];

export function SearchCompaniesButton() {
  const openSearch = useContext(SearchEntry);
  return (
    <button
      type="button"
      className="control w-full sm:w-auto"
      data-variant="primary"
      aria-haspopup="dialog"
      onClick={(event) => openSearch?.(event.currentTarget)}
    >
      Search companies
    </button>
  );
}

export function AppShell({
  title,
  current,
  children,
  account,
  enabled = homeOnly,
  restricted,
  destination = "/",
  searchMarket,
}: {
  title: string;
  current?: Destination;
  children?: ReactNode;
  account?: { name: string };
  enabled?: readonly Destination[];
  restricted?: string;
  destination?: string;
  searchMarket?: { code: string; label: string };
}) {
  const auth = useAccount();
  const signedInUser = auth?.data?.account;
  const visibleAccount = signedInUser ?? account;
  const verified = signedInUser?.verified ?? Boolean(account);
  const signOut = useAction();
  const [panel, setPanel] = useState<Panel | null>(null);
  const [query, setQuery] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const searchTrigger = useRef<HTMLButtonElement>(null);
  const searchOpener = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const panelTitle =
    panel === "menu"
      ? "Menu"
      : panel === "search"
        ? searchMarket
          ? "Search companies"
          : "Search"
        : visibleAccount
          ? "Account"
          : "Sign in";

  useEffect(() => {
    if (!panel) return;
    const element = dialog.current;
    if (!element) return;

    if (!element.open) element.showModal();
    if (panel === "search") {
      search.current?.focus();
    } else {
      closeButton.current?.focus();
    }
  }, [panel]);

  useEffect(() => {
    if (panel !== "menu") return;
    const desktop = window.matchMedia("(min-width: 64rem)");

    function closeOnDesktop() {
      if (!desktop.matches) return;
      dialog.current?.close();
      searchTrigger.current?.focus();
    }

    closeOnDesktop();
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, [panel]);

  const closePanel = () => dialog.current?.close();
  const openSearch: OpenSearch = (trigger) => {
    searchOpener.current = trigger;
    setPanel("search");
  };
  const wordmark = (
    <Link
      href="/"
      className="inline-flex min-h-11 items-center rounded-lg text-xl font-semibold tracking-tight"
    >
      FinFetch
    </Link>
  );

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[16rem_minmax(0,1fr)] lg:grid-rows-[auto_1fr]">
      <a className="control skip-link" href="#main-content">
        Skip to main content
      </a>

      <header className="shell-divider on-surface grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 border-b p-3 sm:grid-cols-[auto_minmax(0,1fr)_auto] sm:px-4 lg:col-start-2 lg:grid-cols-[minmax(0,32rem)_auto] lg:justify-between lg:px-6">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 sm:justify-start lg:hidden">
          <div className="flex min-w-0 items-center gap-2">
            {wordmark}
            <span className="secondary-text text-[0.8125rem]">{title}</span>
          </div>
          <button
            type="button"
            className="control"
            aria-haspopup="dialog"
            aria-expanded={panel === "menu"}
            onClick={() => setPanel("menu")}
          >
            <svg
              aria-hidden="true"
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
            >
              <path d="M3 6h18M3 12h18M3 18h18" />
            </svg>
            Menu
          </button>
        </div>

        <button
          ref={searchTrigger}
          type="button"
          className="control secondary-text col-span-2 w-full justify-start sm:col-span-1"
          aria-haspopup="dialog"
          onClick={(event) => openSearch(event.currentTarget)}
        >
          <svg
            aria-hidden="true"
            width="18"
            height="18"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
          >
            <circle cx="10" cy="10" r="6" />
            <path d="m15 15 5 5" />
          </svg>
          <span>
            {searchMarket
              ? `Search companies in ${searchMarket.code}`
              : "Search symbols or filings"}
          </span>
        </button>

        {visibleAccount ? (
          <button
            type="button"
            className="control hidden sm:inline-flex lg:hidden"
            aria-haspopup="dialog"
            onClick={() => setPanel("account")}
          >
            Account
          </button>
        ) : (
          <Link
            className="control col-start-2 row-start-1 sm:col-start-3 lg:col-start-2"
            href={signInFor(destination)}
          >
            Sign in
          </Link>
        )}
      </header>

      <aside className="shell-divider on-surface hidden flex-col gap-6 border-e p-4 lg:col-start-1 lg:row-span-2 lg:row-start-1 lg:flex">
        <div className="px-3">{wordmark}</div>
        <ShellNavigation
          current={current}
          signedIn={verified}
          enabled={enabled}
        />
        <div className="shell-divider mt-auto space-y-3 border-t pt-4">
          <ThemeOptions />
          {visibleAccount && (
            <button
              type="button"
              className="control w-full wrap-anywhere"
              aria-haspopup="dialog"
              onClick={() => setPanel("account")}
            >
              {visibleAccount.name} · Account
            </button>
          )}
        </div>
      </aside>

      <main
        id="main-content"
        tabIndex={-1}
        className="min-w-0 space-y-4 p-4 sm:p-6 lg:col-start-2 lg:row-start-2 lg:p-8"
      >
        <h1>{restricted && verified ? restricted : title}</h1>
        {restricted ? (
          <PageState
            action={
              verified ? (
                <Link className="control" href="/">
                  Back to Home
                </Link>
              ) : (
                <Link
                  className="control"
                  data-variant="primary"
                  href={
                    signedInUser ? "/account/verify" : signInFor(destination)
                  }
                >
                  {signedInUser ? "Verify email" : "Sign in"}
                </Link>
              )
            }
          >
            {verified
              ? `${restricted} is unavailable.`
              : signedInUser
                ? `Verify your email to open ${restricted}.`
                : `Sign in to open ${restricted}.`}
          </PageState>
        ) : (
          <SearchEntry.Provider value={openSearch}>
            {children}
          </SearchEntry.Provider>
        )}
      </main>

      <dialog
        ref={dialog}
        className="shell-dialog"
        data-drawer={panel === "menu" ? "" : undefined}
        aria-labelledby="shell-panel-title"
        onClose={() => {
          const opener = searchOpener.current;
          searchOpener.current = null;
          setPanel(null);
          opener?.focus();
        }}
      >
        <div className="flex items-center justify-between gap-3">
          <h2 id="shell-panel-title">{panelTitle}</h2>
          <button
            ref={closeButton}
            type="button"
            className="control"
            onClick={closePanel}
          >
            Close
          </button>
        </div>
        {panel === "menu" && (
          <div className="mt-4 space-y-6">
            <ShellNavigation
              current={current}
              signedIn={verified}
              enabled={enabled}
              onNavigate={closePanel}
            />
            <div className="shell-divider space-y-3 border-t pt-4">
              <ThemeOptions />
              {visibleAccount && (
                <button
                  type="button"
                  className="control w-full wrap-anywhere"
                  onClick={() => setPanel("account")}
                >
                  {visibleAccount.name} · Account
                </button>
              )}
            </div>
          </div>
        )}
        {panel === "search" && (
          <div className="mt-4 space-y-3">
            {searchMarket && (
              <p className="secondary-text text-sm">
                Market: {searchMarket.label}
              </p>
            )}
            <label
              className="block text-sm font-medium"
              htmlFor="workspace-search"
            >
              {searchMarket
                ? "Company name or ticker"
                : "Search symbols or filings"}
            </label>
            <div className="flex items-center gap-2">
              <input
                ref={search}
                id="workspace-search"
                className="field"
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (
                    event.key === "Escape" &&
                    !event.nativeEvent.isComposing
                  ) {
                    event.preventDefault();
                    closePanel();
                  }
                }}
                aria-describedby="search-availability"
              />
              <button
                type="button"
                className="control"
                disabled={!query}
                onClick={() => {
                  setQuery("");
                  search.current?.focus();
                }}
              >
                Clear
              </button>
            </div>
            <p id="search-availability" className="secondary-text text-sm">
              {searchMarket
                ? "Company search is not available yet."
                : "Market and filings search is unavailable."}
            </p>
          </div>
        )}
        {panel === "account" && signedInUser && (
          <div className="mt-4 space-y-3">
            <p className="secondary-text text-sm wrap-anywhere">
              {signedInUser.email}
            </p>
            <Feedback error>{signOut.error}</Feedback>
            <div className="flex flex-wrap gap-2">
              <Link
                className="control"
                onClick={closePanel}
                href={verified ? "/settings" : "/account/verify"}
              >
                {verified ? "Settings" : "Verify email"}
              </Link>
              <button
                className="control"
                type="button"
                disabled={signOut.busy}
                onClick={() => {
                  void signOut.run(async () => {
                    await auth?.mutate("/auth/logout");
                    // Use a full navigation so no signed-in state remains in the router.
                    window.location.assign(
                      new URL("/", window.location.origin),
                    );
                  });
                }}
              >
                {signOut.busy ? "Signing out…" : "Sign out"}
              </button>
            </div>
          </div>
        )}
      </dialog>
    </div>
  );
}

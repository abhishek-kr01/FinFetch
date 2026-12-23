"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Feedback, useAction } from "@/components/account/controls";
import { useAccount } from "@/components/account/provider";
import { PageState } from "@/components/page-state";
import { ThemeOptions } from "@/components/theme-options";
import { signInFor } from "@/lib/account-navigation";
import { AccountError } from "@/lib/api/account";
import { readAdminAccess } from "@/lib/api/admin";
import { AdminAccounts, AdminData, AdminJobs, AdminOverview } from "./views";

const sections = [
  {
    label: "Overview",
    icon: "M3 3h8v8H3z M13 3h8v5h-8z M3 13h8v8H3z M13 10h8v11h-8z",
    view: AdminOverview,
  },
  {
    label: "Users",
    icon: "M15 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0z M5 20v-2a7 5 0 0 1 14 0v2",
    view: AdminAccounts,
  },
  {
    label: "Data",
    icon: "M20 6a8 3 0 1 1-16 0 8 3 0 0 1 16 0z M4 6v12a8 3 0 0 0 16 0V6 M4 12a8 3 0 0 0 16 0",
    view: AdminData,
  },
  { label: "Jobs", icon: "M3 12h4l3-6 4 12 3-6h4", view: AdminJobs },
] as const;

export function AdminWorkspace() {
  const { data, failed, mutate, refresh } = useAccount(true);
  const scope = data?.session_scope ?? null;
  const access = useQuery({
    queryKey: ["account", "admin", scope, "access"],
    queryFn: ({ signal }) => readAdminAccess(signal),
    enabled: Boolean(data),
    gcTime: 0,
    refetchInterval: scope ? 15_000 : false,
  });
  const [section, setSection] = useState(0);
  const action = useAction();
  const failureCode =
    access.error instanceof AccountError ? access.error.code : "";
  const back = (
    <Link className="control" href="/">
      Back to FinFetch
    </Link>
  );

  if (!scope || !access.isSuccess) {
    return (
      <main className="mx-auto max-w-3xl space-y-6 px-4 py-12">
        <h1 className="text-2xl font-semibold">FinFetch Admin</h1>
        {failed || access.isError ? (
          <PageState
            announcement="status"
            action={
              <div className="flex flex-wrap gap-2">
                {back}
                {failureCode === "sign_in_required" && (
                  <Link
                    className="control"
                    data-variant="primary"
                    href={signInFor("/admin")}
                  >
                    Sign in
                  </Link>
                )}
                {![
                  "sign_in_required",
                  "admin_required",
                  "admin_unavailable",
                ].includes(failureCode) && (
                  <button
                    type="button"
                    className="control"
                    onClick={() => void (failed ? refresh() : access.refetch())}
                  >
                    Try again
                  </button>
                )}
              </div>
            }
          >
            {failureCode === "sign_in_required"
              ? "Sign in with a verified local administrator account."
              : failureCode === "admin_required"
                ? "Administrator access is required."
                : failureCode === "admin_unavailable"
                  ? "Administration is unavailable."
                  : "Admin access could not be checked."}
          </PageState>
        ) : (
          <PageState announcement="status" action={back}>
            Checking access…
          </PageState>
        )}
      </main>
    );
  }

  const active = sections[section] ?? sections[0];
  const View = active.view;
  return (
    <div className="min-h-svh">
      <a className="skip-link" href="#admin-main">
        Skip to admin content
      </a>
      <header className="border-b border-[var(--divider)]">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-4 py-3 sm:px-6">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="font-semibold">FinFetch Admin</span>
            <span className="secondary-text text-sm">Local workspace</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {back}
            <button
              type="button"
              className="control"
              disabled={action.busy}
              onClick={() =>
                void action.run(async () => {
                  await mutate("/auth/logout");
                  await refresh();
                })
              }
            >
              {action.busy ? "Signing out…" : "Sign out"}
            </button>
          </div>
        </div>
        <div className="mx-auto max-w-7xl px-4">
          <Feedback error>{action.error}</Feedback>
        </div>
      </header>
      <div className="mx-auto grid max-w-7xl gap-4 px-4 sm:px-6 md:grid-cols-[11rem_minmax(0,1fr)] md:gap-6">
        <aside className="min-w-0 pt-4 md:border-r md:border-[var(--divider)] md:pr-4">
          <nav
            aria-label="Admin sections"
            className="grid grid-cols-4 gap-1 md:grid-cols-1 md:gap-2"
          >
            {sections.map(({ label, icon }, index) => (
              <button
                key={label}
                type="button"
                className="control flex min-w-0 gap-2 px-1 text-sm md:justify-start md:px-3"
                data-variant={index === section ? "primary" : "quiet"}
                aria-current={index === section ? "page" : undefined}
                onClick={() => setSection(index)}
              >
                <svg
                  aria-hidden="true"
                  width="17"
                  height="17"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  strokeLinejoin="round"
                  className="hidden shrink-0 min-[420px]:block md:block"
                >
                  <path d={icon} />
                </svg>
                {label}
              </button>
            ))}
          </nav>
          <div className="mt-3 max-w-[14rem] md:mt-8">
            <ThemeOptions />
          </div>
        </aside>
        <main
          id="admin-main"
          tabIndex={-1}
          className="min-w-0 space-y-5 pb-10 md:pt-6"
        >
          <h1 className="text-2xl font-semibold sm:text-3xl">{active.label}</h1>
          <View key={scope} scope={scope} csrf={data?.csrf ?? ""} />
        </main>
      </div>
    </div>
  );
}

"use client";

import { AppShell } from "@/components/app-shell";
import { PageState } from "@/components/page-state";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <AppShell title="Workspace unavailable">
      <PageState
        announcement="alert"
        action={
          <button
            type="button"
            className="control"
            data-variant="primary"
            onClick={reset}
          >
            Retry
          </button>
        }
      >
        This page couldn’t load.
      </PageState>
    </AppShell>
  );
}

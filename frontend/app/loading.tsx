import { AppShell } from "@/components/app-shell";
import { PageState } from "@/components/page-state";

export default function Loading() {
  return (
    <AppShell title="Loading">
      <PageState announcement="status">Loading workspace…</PageState>
    </AppShell>
  );
}

import Link from "next/link";
import { AppShell } from "@/components/app-shell";
import { PageState } from "@/components/page-state";

export default function NotFound() {
  return (
    <AppShell title="Page not found">
      <PageState
        action={
          <Link href="/" className="control" data-variant="primary">
            Back to Home
          </Link>
        }
      >
        This page is unavailable. Check the address or return to Home.
      </PageState>
    </AppShell>
  );
}

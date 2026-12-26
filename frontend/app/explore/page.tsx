import { Suspense } from "react";
import { AppShell } from "@/components/app-shell";
import { ExploreDirectory } from "@/components/explore-directory";

export default function ExplorePage() {
  return (
    <Suspense
      fallback={
        <AppShell title="Explore" heading="Companies" current="explore">
          <p role="status" className="secondary-text">
            Loading companies…
          </p>
        </AppShell>
      }
    >
      <ExploreDirectory />
    </Suspense>
  );
}

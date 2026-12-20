import Link from "next/link";
import { newsSectionHref, type Section } from "@/lib/api/disclosures";
import type { Market } from "@/lib/market";

export function NewsSections({
  current,
  market,
  company = "",
  watchlist = "",
}: {
  current: Section;
  market: Market;
  company?: string;
  watchlist?: string;
}) {
  return (
    <nav aria-label="News sections" className="flex flex-wrap gap-2">
      {(["news", "reports", "events"] as const).map((section) => (
        <Link
          key={section}
          href={newsSectionHref(section, market, company, watchlist)}
          aria-current={section === current ? "page" : undefined}
          className="control capitalize flex-1 sm:flex-none"
          data-variant={section === current ? "primary" : undefined}
        >
          {section}
        </Link>
      ))}
    </nav>
  );
}

import { Disclosures } from "@/components/disclosures";
import { News } from "@/components/news";
import { readMarket } from "@/lib/market";
import { z } from "zod";

export default async function NewsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const market = readMarket(
    typeof params.market === "string" ? params.market : null,
  );
  const company = z.uuid().safeParse(params.company);
  const watchlist = z.uuid().safeParse(params.watchlist);
  if (params.section === "reports" || params.section === "events")
    return (
      <Disclosures
        section={params.section}
        initialMarket={market}
        initialCompany={company.data ?? ""}
        initialWatchlist={
          params.view === "watchlist" ? (watchlist.data ?? "") : ""
        }
      />
    );
  return (
    <News
      initialMarket={market}
      initialCompany={company.data ?? ""}
      initialWatchlist={
        params.view === "watchlist" ? (watchlist.data ?? "") : ""
      }
    />
  );
}

import { Watchlists } from "@/components/watchlists";

export default async function WatchlistsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  return <Watchlists showAlerts={params.view === "alerts"} />;
}

import { MarketHome } from "@/components/market-home";
import { readMarket } from "@/lib/market";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { market } = await searchParams;
  return (
    <MarketHome
      initialMarket={readMarket(typeof market === "string" ? market : null)}
    />
  );
}

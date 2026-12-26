import { Calculators } from "@/components/calculators";
import { readMarket } from "@/lib/market";

export default async function CalculatorsPage({
  searchParams,
}: {
  searchParams: Promise<{ market?: string | string[] }>;
}) {
  const { market } = await searchParams;
  const selected = readMarket(typeof market === "string" ? market : null);
  return <Calculators key={selected} market={selected} />;
}

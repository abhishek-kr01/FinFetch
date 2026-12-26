import { Screener } from "@/components/screener";
import { readScreen } from "@/lib/screener";

export default async function ScreenerPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { market, screen } = await searchParams;
  const initial = readScreen(
    typeof market === "string" ? market : null,
    typeof screen === "string" ? screen : null,
  );
  return <Screener initial={initial} />;
}

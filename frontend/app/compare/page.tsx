import { Comparison } from "@/components/comparison";
import { readComparison } from "@/lib/comparison";

export default async function ComparePage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { market, listings, performance, metrics } = await searchParams;
  const initial = readComparison(
    typeof market === "string" ? market : null,
    typeof listings === "string" ? listings : null,
    typeof performance === "string" ? performance : null,
    typeof metrics === "string" ? metrics : null,
  );
  return <Comparison initial={initial} />;
}

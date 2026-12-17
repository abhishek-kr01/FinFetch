import { notFound } from "next/navigation";
import { z } from "zod";
import { ListingIdentity } from "@/components/listing-identity";

const listingId = z.uuid();
const markets = z.enum(["US", "IN"]);

export default async function ListingPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ market?: string | string[] }>;
}) {
  const { id } = await params;
  const market = markets.safeParse((await searchParams).market);
  if (!market.success || !listingId.safeParse(id).success) notFound();

  return <ListingIdentity id={id.toLowerCase()} market={market.data} />;
}

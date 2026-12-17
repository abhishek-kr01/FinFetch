import { notFound } from "next/navigation";
import { z } from "zod";
import { ListingIdentity } from "@/components/listing-identity";
import {
  sections,
  statements,
  type StatementKind,
} from "@/lib/company-research";

const listingId = z.uuid();
const markets = z.enum(["US", "IN"]);

export default async function ListingPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { id } = await params;
  const query = await searchParams;
  const market = markets.safeParse(query.market);
  if (!market.success || !listingId.safeParse(id).success) notFound();

  const section = sections.find((value) => value === query.view) ?? "overview";
  const statement =
    typeof query.statement === "string" &&
    Object.hasOwn(statements, query.statement)
      ? (query.statement as StatementKind)
      : "income";
  const cadence = query.period === "quarter" ? "quarter" : "annual";
  const revision = query.revision === "original" ? "original" : "latest";
  return (
    <ListingIdentity
      id={id.toLowerCase()}
      market={market.data}
      section={section}
      statement={statement}
      cadence={cadence}
      revision={revision}
    />
  );
}

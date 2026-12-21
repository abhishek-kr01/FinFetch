import { notFound } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { destinations } from "@/components/shell-navigation";

const restricted = destinations.filter(
  (item) => !item.guest && item.id !== "watchlists" && item.id !== "ai",
);

export const dynamicParams = false;

export function generateStaticParams() {
  return restricted.map((item) => ({ section: item.id }));
}

export default async function RestrictedPage({
  params,
}: {
  params: Promise<{ section: string }>;
}) {
  const { section } = await params;
  const destination = restricted.find((item) => item.id === section);
  if (!destination) notFound();

  return (
    <AppShell
      title="Access denied"
      restricted={destination.label}
      destination={destination.href}
    />
  );
}

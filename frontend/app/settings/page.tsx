import { AccountSettings } from "@/components/account/settings";

export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  return (
    <AccountSettings
      confirmDeletion={params.confirm === "delete"}
      linked={params.notice === "linked"}
      googleFailed={params.notice === "google_failed"}
    />
  );
}

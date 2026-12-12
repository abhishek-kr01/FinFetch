import { notFound } from "next/navigation";
import { AccountAccess } from "@/components/account/access";
import { accountSteps } from "@/lib/account-navigation";

export default async function AccountPage({
  params,
}: {
  params: Promise<{ step: string }>;
}) {
  const { step } = await params;
  const known = accountSteps.find((item) => item === step);
  if (!known) notFound();
  return <AccountAccess step={known} />;
}

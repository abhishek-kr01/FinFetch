import type { Metadata } from "next";
import { AdminWorkspace } from "@/components/admin/workspace";

export const dynamic = "force-dynamic";
export const metadata: Metadata = {
  title: "FinFetch Admin",
  robots: { index: false, follow: false },
};

export default function AdminPage() {
  return <AdminWorkspace />;
}

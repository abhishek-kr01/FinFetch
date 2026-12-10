import { ServiceStatus } from "@/components/service-status";

export default function Page() {
  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-3xl font-semibold">FinFetch</h1>
      <p className="mt-3 text-muted-foreground">
        Engineering foundation. Synthetic data mode.
      </p>
      <ServiceStatus />
    </main>
  );
}

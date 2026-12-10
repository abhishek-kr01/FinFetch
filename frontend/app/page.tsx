import { AppShell } from "@/components/app-shell";
import { ServiceStatus } from "@/components/service-status";

export default function Page() {
  return (
    <AppShell title="Home" current="home">
      <section
        className="panel max-w-3xl space-y-4 p-4 sm:p-6"
        aria-labelledby="workspace-title"
      >
        <h2 id="workspace-title">FinFetch</h2>
        <p className="secondary-text">Synthetic data mode.</p>
        <ServiceStatus />
      </section>
    </AppShell>
  );
}

"use client";

import { useEffect, useState } from "react";
import { getReadiness } from "@/lib/api/status";
import { cn } from "@/lib/utils";

export function ServiceStatus() {
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState<"checking" | "ready" | "unavailable">(
    "checking",
  );

  useEffect(() => {
    const controller = new AbortController();
    void getReadiness(controller.signal).then((ready) => {
      if (!controller.signal.aborted) {
        setStatus(ready ? "ready" : "unavailable");
      }
    });
    return () => controller.abort();
  }, [attempt]);

  return (
    <section className="mt-8 space-y-3" aria-label="Service health">
      <p role="status">
        {status === "checking" && "Checking API readiness…"}
        {status === "ready" && "API and database ready"}
        {status === "unavailable" && "API or database unavailable"}
      </p>
      {status === "unavailable" && (
        <button
          type="button"
          className={cn(
            "rounded-md bg-primary px-4 py-2 text-sm text-primary-foreground",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary",
          )}
          onClick={() => {
            setStatus("checking");
            setAttempt((value) => value + 1);
          }}
        >
          Retry check
        </button>
      )}
    </section>
  );
}

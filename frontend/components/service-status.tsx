"use client";

import { useEffect, useRef, useState } from "react";
import { getReadiness } from "@/lib/api/status";

export function ServiceStatus() {
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState<"checking" | "ready" | "unavailable">(
    "checking",
  );
  const message = useRef<HTMLParagraphElement>(null);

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
    <section
      className="shell-divider space-y-3 border-t pt-4"
      aria-label="Service health"
    >
      <p
        ref={message}
        role="status"
        tabIndex={-1}
        className="text-sm"
        style={{
          color:
            status === "ready"
              ? "var(--success)"
              : status === "unavailable"
                ? "var(--error)"
                : "var(--muted)",
        }}
      >
        {status === "checking" && "Checking API readiness…"}
        {status === "ready" && "API and database ready"}
        {status === "unavailable" && "API or database unavailable"}
      </p>
      {status === "unavailable" && (
        <button
          type="button"
          className="control"
          data-variant="primary"
          onClick={() => {
            setStatus("checking");
            setAttempt((value) => value + 1);
            message.current?.focus();
          }}
        >
          Retry check
        </button>
      )}
    </section>
  );
}

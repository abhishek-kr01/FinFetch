const readinessPath = "/api/v1/health/ready";

function isReady(value: unknown): value is { status: "ready" } {
  return (
    typeof value === "object" &&
    value !== null &&
    "status" in value &&
    value.status === "ready"
  );
}

export async function getReadiness(signal?: AbortSignal): Promise<boolean> {
  const timeout = AbortSignal.timeout(5_000);
  try {
    const response = await fetch(readinessPath, {
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
      cache: "no-store",
    });
    if (!response.ok) return false;
    const payload: unknown = await response.json();
    return isReady(payload);
  } catch {
    return false;
  }
}

import { describe, expect, it, vi } from "vitest";
import { getReadiness } from "../../lib/api/status";

describe("same-origin readiness client", () => {
  it("recognizes the API success contract and bypasses cache", async () => {
    const request = vi
      .fn()
      .mockResolvedValue(Response.json({ status: "ready" }));
    vi.stubGlobal("fetch", request);
    await expect(getReadiness()).resolves.toBe(true);
    expect(request).toHaveBeenCalledWith(
      "/api/v1/health/ready",
      expect.objectContaining({
        cache: "no-store",
        signal: expect.any(AbortSignal),
      }),
    );
  });

  it.each([
    [
      "an error status",
      () => Response.json({ status: "ready" }, { status: 503 }),
    ],
    ["an unexpected response", () => Response.json({ status: "ok" })],
    ["non-JSON proxy output", () => new Response("bad gateway")],
  ])("keeps %s unavailable", async (_, response) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response()));
    await expect(getReadiness()).resolves.toBe(false);
  });
});

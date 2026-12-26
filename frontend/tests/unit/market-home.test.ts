import { afterEach, describe, expect, it, vi } from "vitest";
import { readMarketHome } from "../../lib/api/market-home";

const unavailable = {
  data_mode: "synthetic",
  is_demo: true,
  market: "US",
  sample: null,
};

afterEach(() => vi.unstubAllGlobals());

describe("same-origin market Home client", () => {
  it("accepts the empty snapshot contract and bypasses cache", async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json(unavailable));
    vi.stubGlobal("fetch", fetch);

    await expect(
      readMarketHome("US", new AbortController().signal),
    ).resolves.toBeNull();
    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/research/home?market=US",
      expect.objectContaining({
        cache: "no-store",
        signal: expect.any(AbortSignal),
      }),
    );
  });

  it.each([
    [
      "an error status with an otherwise valid payload",
      () => Response.json(unavailable, { status: 503 }),
    ],
    ["an unexpected JSON response", () => Response.json({ status: "ready" })],
    ["non-JSON proxy output", () => new Response("bad gateway")],
  ])("rejects %s", async (_, response) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response()));
    await expect(
      readMarketHome("US", new AbortController().signal),
    ).rejects.toThrow();
  });
});

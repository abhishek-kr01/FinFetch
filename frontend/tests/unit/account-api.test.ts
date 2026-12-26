import { expect, test, vi } from "vitest";
import { readAccountContext, writeAccount } from "../../lib/api/account";
import { accountDestination } from "../../lib/account-navigation";

const id = "b".repeat(32);
const csrf = "a".repeat(64);
const session = "7241e026-daf7-410d-8d38-5803936aba0e";

test("context accepts a consistent account scope and rejects partial or malformed data", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        fixtures: true,
        csrf,
        account: null,
        session_scope: null,
      }),
    )
    .mockResolvedValueOnce(
      Response.json(
        { fixtures: true, csrf, account: null, session_scope: session },
        {
          headers: { "X-Request-ID": id },
        },
      ),
    );
  vi.stubGlobal("fetch", fetch);
  await expect(readAccountContext()).resolves.toMatchObject({
    account: null,
  });
  await expect(readAccountContext()).rejects.toMatchObject({
    code: "invalid_response",
    requestId: id,
  });
  expect(fetch).toHaveBeenCalledWith(
    "/api/v1/auth/context",
    expect.objectContaining({ cache: "no-store", credentials: "same-origin" }),
  );
});

test("writes validate status, safe fixture links, and redacted problem metadata", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ link: "//external.example.test/" }))
    .mockResolvedValueOnce(Response.json({ status: "check_email" }))
    .mockResolvedValueOnce(
      Response.json(
        { code: "rate_limited", message: "Retry later.", request_id: id },
        {
          status: 429,
          headers: { "Retry-After": "60" },
        },
      ),
    )
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetch);
  await expect(
    writeAccount("/auth/fixture/message?purpose=verify", csrf),
  ).rejects.toMatchObject({ code: "invalid_response" });
  await expect(writeAccount("/auth/forgot", csrf)).rejects.toMatchObject({
    code: "invalid_response",
  });
  await expect(writeAccount("/auth/forgot", csrf)).rejects.toMatchObject({
    code: "rate_limited",
    retryAfter: 60,
    requestId: id,
  });
  await expect(
    writeAccount(`/me/sessions/${session}`, csrf, undefined, "DELETE"),
  ).resolves.toBeUndefined();
  expect(fetch).toHaveBeenLastCalledWith(
    `/api/v1/me/sessions/${session}`,
    expect.objectContaining({
      method: "DELETE",
      headers: expect.objectContaining({ "X-FinFetch-CSRF": csrf }),
    }),
  );
});

test("sign-in return destinations allow only implemented local destinations", () => {
  expect(accountDestination("/settings")).toBe("/settings");
  for (const invalid of [
    "https://external.example.test",
    "//external.example.test",
    "/%2fexternal.example.test",
    "/settings?unexpected=1",
  ]) {
    expect(accountDestination(invalid)).toBe("/");
  }
});

import { expect, test } from "@playwright/test";

test("the frontend origin forwards readiness to FastAPI and PostgreSQL", async ({
  request,
}) => {
  const response = await request.get("/api/v1/health/ready");
  expect(response.ok()).toBe(true);
  expect(await response.json()).toEqual({ status: "ready" });
  expect(response.headers()["x-request-id"]).toBeTruthy();
  expect(response.headers()["cache-control"]).toBe("no-store");
});

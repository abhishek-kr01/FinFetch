import { expect, test } from "@playwright/test";

test("the foundation page reaches the API and PostgreSQL on the browser origin", async ({
  page,
}) => {
  const ready = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/health/ready"),
  );
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "FinFetch" })).toBeVisible();
  await expect(
    page.getByText("Synthetic data mode", { exact: false }),
  ).toBeVisible();
  await expect(page.getByRole("status")).toHaveText("API and database ready");
  const response = await ready;
  expect(new URL(response.url()).origin).toBe(new URL(page.url()).origin);
  expect(response.headers()["x-request-id"]).toBeTruthy();
  expect(response.headers()["cache-control"]).toBe("no-store");
});

test("an unavailable API exposes a keyboard-operable retry", async ({
  page,
}) => {
  await page.route(
    "**/api/v1/health/ready",
    (route) => route.fulfill({ status: 503, body: "{}" }),
    {
      times: 1,
    },
  );
  await page.goto("/");
  await expect(page.getByRole("status")).toHaveText(
    "API or database unavailable",
  );
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to main content" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Retry check" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status")).toHaveText("API and database ready");
  await expect(page.getByRole("status")).toBeFocused();
});

import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import type { Alert, Notification } from "@/lib/api/alerts";

const id = "00000000-0000-4000-8000-000000000101";
const ruleId = "00000000-0000-4000-8000-000000000102";
const scope = "00000000-0000-4000-8000-000000000103";
const newId = "00000000-0000-4000-8000-000000000104";
const stamp = "2024-07-09T20:00:00Z";
const listing = {
  data_mode: "synthetic" as const,
  is_demo: true as const,
  instrument_id: id,
  issuer_id: id,
  issuer_name: "Synthetic Maple Grid",
  market: "US" as const,
  exchange_mic: "XNAS" as const,
  symbol: "SYNTH",
  currency: "USD" as const,
  kind: "equity" as const,
  source_ref: "finfetch:synthetic:catalog:v1:US",
};
const initial: Alert = {
  id: ruleId,
  instrument_id: id,
  market: "US",
  currency: "USD",
  listing,
  kind: "price",
  direction: "above",
  threshold: "45.00",
  enabled: true,
  status: "active",
  last_evaluated_at: stamp,
  last_triggered_at: stamp,
  data_mode: "synthetic",
};
const notice: Notification = {
  id,
  listing,
  market: "US",
  currency: "USD",
  kind: "price",
  direction: "above",
  threshold: "45.00",
  created_at: stamp,
  read_at: null,
  observation_at: stamp,
  observed_value: "46.00",
  close: "46.00",
  data_mode: "synthetic",
};

test("Alerts and Notifications preserve private interactions and responsive accessibility", async ({
  page,
}) => {
  test.setTimeout(90_000);
  let rules = [initial];
  let notification = { ...notice };
  let available = true;
  await page.route("**/api/v1/auth/context", (route) =>
    route.fulfill({
      json: {
        fixtures: true,
        csrf: "b".repeat(64),
        session_scope: scope,
        account: {
          name: "Fixture Researcher",
          email: "fixture@example.test",
          verified: true,
          has_password: true,
          google_linked: false,
          welcome_pending: false,
          theme: "system",
          email_alerts: false,
        },
      },
    }),
  );
  await page.route("**/api/v1/instruments?*", (route) =>
    route.fulfill({
      json: {
        data_mode: "synthetic",
        is_demo: true,
        items: [listing],
        next_cursor: null,
        reason: null,
      },
    }),
  );
  await page.route("**/api/v1/alerts", (route) => {
    if (route.request().method() === "GET")
      return route.fulfill({
        json: {
          items: rules,
          eligible_markets: available ? ["US", "IN"] : [],
          email_available: false,
        },
      });
    expect(route.request().headers()["x-finfetch-csrf"]).toBe("b".repeat(64));
    const body = route.request().postDataJSON();
    expect(body).toMatchObject({
      instrument_id: id,
      market: "US",
      kind: "price",
      direction: "above",
      threshold: "50",
    });
    const added: Alert = {
      ...initial,
      id: newId,
      threshold: "50",
      status: "awaiting_data",
      last_triggered_at: null,
      last_evaluated_at: null,
    };
    rules = [...rules, added];
    return route.fulfill({ status: 201, json: added });
  });
  await page.route("**/api/v1/alerts/*", (route) => {
    expect(route.request().headers()["x-finfetch-csrf"]).toBe("b".repeat(64));
    const target = route.request().url().split("/").at(-1);
    if (route.request().method() === "DELETE") {
      rules = rules.filter((item) => item.id !== target);
      return route.fulfill({ status: 204 });
    }
    const body = route.request().postDataJSON();
    rules = rules.map((item) =>
      item.id === target
        ? {
            ...item,
            ...body.condition,
            enabled: body.enabled ?? item.enabled,
            status: body.enabled === false ? "paused" : "awaiting_data",
          }
        : item,
    );
    return route.fulfill({ json: rules.find((item) => item.id === target) });
  });
  await page.route("**/api/v1/notifications?*", (route) => {
    const unread =
      new URL(route.request().url()).searchParams.get("unread") === "true";
    return route.fulfill({
      json: {
        items: unread && notification.read_at ? [] : [notification],
        unread_count: notification.read_at ? 0 : 1,
        next_cursor: null,
        email_available: false,
      },
    });
  });
  await page.route("**/api/v1/notifications/*", (route) => {
    expect(route.request().headers()["x-finfetch-csrf"]).toBe("b".repeat(64));
    notification = {
      ...notification,
      read_at: route.request().postDataJSON().read ? stamp : null,
    };
    return route.fulfill({ status: 204 });
  });
  await page.goto("/watchlists?view=alerts");
  await expect(
    page.getByText("Price crosses to or above USD 45.00"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Create alert", exact: true }).click();
  await page.getByRole("button", { name: "Add company" }).click();
  await page
    .getByRole("button", { name: /Add Synthetic Maple Grid on/ })
    .click();
  await page.getByRole("textbox", { name: "Price (USD)" }).fill("50");
  await page.getByRole("button", { name: "Save alert" }).click();
  await expect(
    page.getByText("Price crosses to or above USD 50", { exact: true }),
  ).toBeVisible();
  const added = page
    .getByRole("listitem")
    .filter({ hasText: "Price crosses to or above USD 50" });
  await added.getByRole("button", { name: /Edit alert/ }).click();
  await page.getByRole("textbox", { name: "Price (USD)" }).fill("51");
  await page.getByRole("button", { name: "Save alert" }).click();
  await expect(
    page.getByText("Price crosses to or above USD 51", { exact: true }),
  ).toBeVisible();
  const row = page
    .getByRole("listitem")
    .filter({ hasText: "Price crosses to or above USD 45.00" });
  await row.getByRole("button", { name: /Pause alert/ }).click();
  await expect(row.getByText("Paused", { exact: true })).toBeVisible();
  await row.getByRole("button", { name: /Resume alert/ }).click();
  await expect(row.getByText("Awaiting data", { exact: true })).toBeVisible();
  await page
    .getByRole("listitem")
    .filter({ hasText: "Price crosses to or above USD 51" })
    .getByRole("button", { name: /Delete alert/ })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Delete alert", exact: true })
    .click();
  await expect(page.getByText("Alert deleted.")).toBeVisible();
  for (const theme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: theme });
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      expect(
        (
          await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
            .analyze()
        ).violations,
      ).toEqual([]);
      if (width !== 768)
        await page.screenshot({
          path: test.info().outputPath(`alerts-${theme}-${width}.png`),
          fullPage: true,
        });
    }
  }
  await page.getByRole("link", { name: /Notifications, 1 unread/ }).click();
  await expect(page.getByText(/Observed USD 46.00/)).toBeVisible();
  await page.getByRole("button", { name: "Mark as read" }).click();
  await expect(
    page.getByRole("button", { name: "Mark as unread" }),
  ).toBeVisible();
  await page
    .getByRole("group", { name: "Notification filter" })
    .getByRole("button", { name: /^Unread/ })
    .click();
  await expect(page.getByText("No unread notifications.")).toBeVisible();
  await page.getByRole("button", { name: "All" }).click();
  await page.getByRole("button", { name: "Mark as unread" }).click();
  await expect(
    page.getByRole("button", { name: "Mark as read" }),
  ).toBeVisible();
  for (const theme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: theme });
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      expect(
        (
          await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
            .analyze()
        ).violations,
      ).toEqual([]);
      if (width !== 768)
        await page.screenshot({
          path: test.info().outputPath(`inbox-${theme}-${width}.png`),
          fullPage: true,
        });
    }
  }
  available = false;
  await page.goto("/watchlists?view=alerts");
  await expect(
    page.getByRole("button", { name: "Create alert", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByText(/Monitoring requires a qualified financial data source/),
  ).toBeVisible();
});

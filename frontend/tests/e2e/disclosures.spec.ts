import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const id = "00000000-0000-4000-8000-000000000101";
const stamp = "2026-12-19T17:00:00Z";

test("Reports and Events show date precision, responsive themes, and source permission states", async ({
  page,
}) => {
  test.setTimeout(90_000);
  await page.route("**/api/v1/auth/context", (route) =>
    route.fulfill({
      json: {
        fixtures: true,
        csrf: "b".repeat(64),
        session_scope: null,
        account: null,
      },
    }),
  );
  await page.route(/\/api\/v1\/(reports|events)\?/, (route) => {
    const url = new URL(route.request().url());
    const market = url.searchParams.get("market");
    const report = url.pathname.endsWith("/reports");
    const common = {
      id,
      market,
      mode: "synthetic",
      publisher: "FinFetch synthetic fixture",
      original_url: null,
      source_status: "fresh",
      revalidated_at: stamp,
      company: null,
      listings: [],
    };
    const item = report
      ? {
          ...common,
          title: "Synthetic annual filing",
          kind: "annual",
          form: "annual-amended",
          period_end: "2024-03-31",
          filing_date: "2024-06-10",
          accepted_at: null,
          amended: true,
        }
      : {
          ...common,
          title: "Synthetic policy meeting",
          kind: "economic",
          status: "tentative",
          starts_on: "2027-01-26",
          ends_on: "2027-01-27",
          starts_at: null,
          zone: market === "US" ? "America/New_York" : "Asia/Kolkata",
          publication_date: null,
          revision: 1,
        };
    return route.fulfill({
      json: {
        market,
        items: url.searchParams.get("q") === "missing" ? [] : [item],
        sources: [
          {
            publisher: common.publisher,
            mode: "synthetic",
            status: "fresh",
            last_success_at: stamp,
          },
        ],
        next_cursor: null,
        coverage_unavailable: false,
        today: "2026-12-20",
      },
    });
  });
  await page.goto("/news?section=reports");
  await expect(
    page.getByRole("heading", { name: "Synthetic annual filing" }),
  ).toBeVisible();
  await expect(page.getByText(/Period end 31 Mar 2024/)).toBeVisible();
  await expect(page.getByText("Amended", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: /Open source/ })).toHaveCount(0);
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
    }
  }
  await page
    .getByRole("navigation", { name: "News sections" })
    .getByRole("link", { name: "events" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Synthetic policy meeting" }),
  ).toBeVisible();
  await expect(
    page.getByText(/time not announced.*America\/New_York/),
  ).toBeVisible();
  await page.getByRole("radio", { name: "India" }).press("Space");
  await expect(page.getByText(/Asia\/Kolkata/)).toBeVisible();
  await page.getByRole("button", { name: "My watchlists" }).click();
  await expect(page.getByText(/Sign in with a verified account/)).toBeVisible();
  await page.getByRole("button", { name: "My watchlists" }).click();
  await page
    .getByRole("searchbox", { name: "Search events and companies" })
    .fill("missing");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(
    page.getByText("No matching events in the selected range."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  for (const theme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: theme });
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await expect(
        page.getByRole("heading", { name: "Synthetic policy meeting" }),
      ).toBeVisible();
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
    }
  }
});

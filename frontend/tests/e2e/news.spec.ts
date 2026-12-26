import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const id = "00000000-0000-4000-8000-000000000101";
const otherId = "00000000-0000-4000-8000-000000000102";
const scope = "00000000-0000-4000-8000-000000000103";
const listId = "00000000-0000-4000-8000-000000000104";
const stamp = "2026-12-19T17:00:00Z";

async function feed(page: Page, signedIn: boolean) {
  let saved = false;
  await page.route("**/api/v1/auth/context", (route) =>
    route.fulfill({
      json: {
        fixtures: true,
        csrf: "b".repeat(64),
        session_scope: signedIn ? scope : null,
        account: signedIn
          ? {
              name: "Fixture Researcher",
              email: "fixture@example.test",
              verified: true,
              has_password: true,
              google_linked: false,
              welcome_pending: false,
              theme: "system",
              email_alerts: false,
            }
          : null,
      },
    }),
  );
  await page.route("**/api/v1/watchlists", (route) =>
    route.fulfill({ json: [{ id: listId, name: "Core companies", count: 1 }] }),
  );
  await page.route("**/api/v1/news?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const market = params.get("market");
    const isSaved = params.get("view") === "saved";
    if (params.get("view") === "watchlist")
      expect(params.get("watchlist_id")).toBe(listId);
    const item = {
      id: market === "US" ? id : otherId,
      headline:
        market === "US"
          ? "Example US agency announcement"
          : "Example Indian agency announcement",
      publisher:
        market === "US" ? "Federal Reserve Board" : "Reserve Bank of India",
      market,
      mode: "real",
      original_url:
        market === "US"
          ? "https://www.federalreserve.gov/news/example"
          : "https://www.rbi.org.in/news/example",
      category: "Official announcements",
      sector: null,
      published_date: "2026-12-19",
      published_at: market === "US" ? stamp : null,
      retrieved_at: stamp,
      source_status: "fresh",
      companies: [],
      bookmarked: market === "US" && saved,
    };
    const items =
      (isSaved && !saved) || params.get("q") === "missing" ? [] : [item];
    return route.fulfill({
      json: {
        market,
        items,
        sources: [
          {
            publisher: item.publisher,
            mode: "real",
            status: "fresh",
            last_success_at: stamp,
          },
          {
            publisher: "Synthetic fixture",
            mode: "synthetic",
            status: "failed",
            last_success_at: null,
          },
        ],
        next_cursor: null,
        sectors: [],
        coverage_unavailable: false,
      },
    });
  });
  await page.route(`**/api/v1/news/${id}/bookmark`, (route) => {
    expect(route.request().headers()["x-finfetch-csrf"]).toBe("b".repeat(64));
    saved = route.request().method() === "PUT";
    return route.fulfill({ status: 204 });
  });
}

test("News preserves source links and dates, filters markets and gates private feeds", async ({
  page,
}) => {
  await feed(page, false);
  await page.goto("/news");
  await expect(
    page.getByRole("heading", { name: "Example US agency announcement" }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: /Open source/ })).toHaveAttribute(
    "href",
    "https://www.federalreserve.gov/news/example",
  );
  await expect(page.getByText(/1 of 2 sources/)).toBeVisible();
  await page.getByRole("radio", { name: "India" }).press("Space");
  await expect(
    page.getByRole("heading", { name: "Example Indian agency announcement" }),
  ).toBeVisible();
  await expect(page.getByText(/Date only — time unavailable/)).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Example US agency announcement" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Saved", exact: true }).click();
  await expect(
    page.getByRole("link", { name: "Sign in", exact: true }).last(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Continue as guest" }).click();
  await page
    .getByRole("searchbox", { name: "Search headlines and companies" })
    .fill("missing");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("No matching headlines.")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(
    page.getByRole("heading", { name: "Example Indian agency announcement" }),
  ).toBeVisible();
});

test("News bookmark, owned watchlist feed and responsive accessibility", async ({
  page,
}, testInfo) => {
  test.setTimeout(60_000);
  await feed(page, true);
  await page.goto("/news");
  await page.getByRole("button", { name: /^Bookmark: Example US/ }).click();
  await expect(page.getByText("Bookmarked article.")).toBeVisible();
  await page
    .getByRole("button", { name: "Saved", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("button", { name: /^Saved, remove bookmark: Example US/ }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: /^Saved, remove bookmark: Example US/ })
    .click();
  await expect(page.getByText("No saved headlines yet.")).toBeVisible();
  await page.getByRole("button", { name: "Re-save" }).click();
  await expect(
    page.getByRole("heading", { name: "Example US agency announcement" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "My watchlists" }).click();
  await expect(page.getByLabel("Select watchlist")).toHaveValue(listId);
  await expect(
    page.getByRole("heading", { name: "Example US agency announcement" }),
  ).toBeVisible();
  for (const [width, scheme] of [
    [320, "light"],
    [390, "dark"],
    [768, "light"],
    [1440, "dark"],
    [1440, "light"],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: scheme });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(violations).toEqual([]);
    await page.screenshot({
      path: testInfo.outputPath(`news-${width}-${scheme}.png`),
      fullPage: true,
    });
  }
});

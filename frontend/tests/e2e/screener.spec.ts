import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const demo = { data_mode: "synthetic", is_demo: true };
const stamp = "2024-07-05T20:00:00Z";
const maple = {
  listing: {
    ...demo,
    instrument_id: "00000000-0000-4000-8000-000000000001",
    issuer_id: "00000000-0000-4000-8000-000000000011",
    market: "US",
    issuer_name: "Synthetic Maple Grid",
    exchange_mic: "XNAS",
    symbol: "SYNTH",
    currency: "USD",
    kind: "equity",
    source_ref: "finfetch:synthetic:catalog:v1:US",
  },
  revenue: "12100000.00000001",
  net_margin: "0.2",
  operating_cash_flow: "3000000",
  period_end: "2024-03-31",
  basis: "us_gaap",
  accession: "demo-amended",
  source: {
    feed_scope: "synthetic",
    source_ref: "finfetch:synthetic:financial:v1:US",
    published_at: stamp,
    retrieved_at: stamp,
    revalidated_at: null,
  },
};
const cedar = {
  ...maple,
  listing: {
    ...maple.listing,
    instrument_id: "00000000-0000-4000-8000-000000000002",
    issuer_name: "Synthetic Cedar Works",
  },
  revenue: "0",
  net_margin: null,
  operating_cash_flow: "0",
};
const monsoon = {
  ...maple,
  listing: {
    ...maple.listing,
    instrument_id: "00000000-0000-4000-8000-000000000003",
    market: "IN",
    issuer_name: "Synthetic Monsoon Textiles",
    exchange_mic: "XNSE",
    symbol: "SYNTH&M",
    currency: "INR",
  },
  basis: "ind_as",
};
const cursor = `${"0".repeat(32)}.${"a".repeat(64)}`;

function results(
  market = "US",
  items: (typeof maple | typeof cedar | typeof monsoon)[] = [maple],
  more = false,
) {
  return {
    ...demo,
    market,
    items,
    as_of: stamp,
    universe_size: 2,
    matched_count: more ? 2 : items.length,
    excluded_missing: 0,
    next_cursor: more ? cursor : null,
    margin_available: true,
    reason: null,
  };
}

async function checkAxe(page: Page) {
  const scan = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(scan.violations).toEqual([]);
}

test("combines exact thresholds, paginates, sorts and isolates markets", async ({
  page,
}) => {
  await page.route("**/api/v1/research/screen", (route) => {
    const body = route.request().postDataJSON();
    if (body.market === "IN") {
      expect(body.exchange).toBeNull();
      expect(body.filters).toEqual([]);
      return route.fulfill({ json: results("IN", [monsoon]) });
    }
    if (body.filters.length) {
      expect(body.filters).toEqual([
        { field: "revenue", op: "gte", value: "12100001" },
        { field: "operating_cash_flow", op: "lte", value: "-1500000" },
      ]);
      expect(body.exchange).toBe("XNAS");
      return route.fulfill({ json: results("US", []) });
    }
    if (body.cursor) {
      expect(body.cursor).toBe(cursor);
      return route.fulfill({
        json: { ...results("US", [cedar]), matched_count: 2 },
      });
    }
    if (body.sort.field === "revenue") {
      expect(body.sort.direction).toBe("asc");
      return route.fulfill({ json: results("US", [cedar, maple]) });
    }
    return route.fulfill({ json: results("US", [maple], true) });
  });
  await page.goto("/explore?market=US");
  await page.getByRole("link", { name: "Open Screener" }).click();
  const main = page.getByRole("main");
  await expect(
    main.getByRole("link", { name: /Synthetic Maple Grid/ }),
  ).toHaveAttribute(
    "href",
    `/companies/${maple.listing.instrument_id}?market=US`,
  );
  await main.getByRole("button", { name: "Load more" }).click();
  await expect(
    main.getByRole("link", { name: /Synthetic Cedar Works/ }),
  ).toBeVisible();
  await expect(main.getByRole("status").first()).toBeFocused();
  await main
    .getByRole("button", {
      name: "Sort by Annual revenue (USD M)",
      exact: true,
    })
    .click();
  await expect(main.locator("th[aria-sort=ascending]")).toContainText(
    "Annual revenue",
  );
  await expect(main.getByRole("table").getByRole("link").first()).toContainText(
    "Synthetic Cedar Works",
  );
  await main.getByText("Columns", { exact: true }).click();
  await main.getByLabel("Show operating cash flow").check();
  await expect(
    main.getByRole("columnheader", { name: /Operating cash flow/ }),
  ).toBeVisible();
  await main.getByLabel("Exchange", { exact: true }).selectOption("XNAS");
  // A seventh decimal is rejected and the draft stays intact.
  await main
    .getByLabel("Annual revenue (USD millions)", { exact: true })
    .fill("12.1000001");
  await main.getByRole("button", { name: "Apply filters" }).click();
  await expect(
    main.getByText("Enter a valid number with up to six decimal places."),
  ).toBeVisible();
  await expect(
    main.getByLabel("Annual revenue (USD millions)", { exact: true }),
  ).toBeFocused();
  await main
    .getByLabel("Annual revenue (USD millions)", { exact: true })
    .fill("12.100001");
  await main.getByText("Advanced filters", { exact: true }).click();
  await main.getByLabel("Operating cash flow operator").selectOption("lte");
  await main
    .getByLabel("Operating cash flow (USD millions)", { exact: true })
    .fill("-1.5");
  await main.getByRole("button", { name: "Apply filters" }).click();
  await expect(
    main.getByText("No listings match these filters."),
  ).toBeVisible();
  await main.getByRole("radio", { name: "India" }).press("Space");
  await expect(
    main.getByRole("link", { name: /Synthetic Monsoon Textiles/ }),
  ).toBeVisible();
  await expect(
    main.getByLabel("Annual revenue (INR crore)", { exact: true }),
  ).toBeEmpty();
  await expect(main.getByLabel("Exchange", { exact: true })).toHaveValue("");
});

test("keeps filters during errors and saves only the applied definition", async ({
  page,
}) => {
  let count = 0;
  await page.route("**/api/v1/auth/context", (route) =>
    route.fulfill({
      json: {
        fixtures: true,
        csrf: "b".repeat(64),
        session_scope: "00000000-0000-4000-8000-000000000011",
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
  await page.route("**/api/v1/research/screen", (route) => {
    if (++count === 2) return route.fulfill({ status: 503 });
    return route.fulfill({ json: results() });
  });
  await page.route("**/api/v1/research/saved-screens", (route) => {
    expect(route.request().headers()["x-finfetch-csrf"]).toBe("b".repeat(64));
    const saved = route.request().postDataJSON();
    expect(saved.title).toBe("Annual research");
    expect(saved.spec.filters).toEqual([
      { field: "revenue", op: "gte", value: "10000000" },
    ]);
    return route.fulfill({
      status: 201,
      json: { ...saved, id: "00000000-0000-4000-8000-000000000011" },
    });
  });
  await page.goto("/explore/screener");
  await expect(page.getByRole("table")).toBeVisible();
  await page
    .getByLabel("Annual revenue (USD millions)", { exact: true })
    .fill("10");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByText("Couldn’t load results.")).toBeVisible();
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.getByRole("table")).toBeVisible();
  await expect(
    page.getByLabel("Annual revenue (USD millions)", { exact: true }),
  ).toHaveValue("10");
  const save = page.getByRole("button", { name: "Save screen", exact: true });
  await save.click();
  const dialog = page.getByRole("dialog", { name: "Save screen" });
  await dialog.getByLabel("Screen name").fill("Annual research");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(dialog.getByText("Screen saved.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await expect(save).toBeFocused();
});

test("reflows at phone, tablet and desktop sizes and supports both color schemes", async ({
  page,
}) => {
  await page.route("**/api/v1/auth/context", (route) =>
    route.fulfill({
      json: {
        fixtures: true,
        csrf: "b".repeat(64),
        account: null,
        session_scope: null,
      },
    }),
  );
  await page.route("**/api/v1/research/screen", (route) =>
    route.fulfill({ json: results("US", [maple, cedar]) }),
  );
  for (const [width, colorScheme] of [
    [320, "light"],
    [390, "dark"],
    [768, "dark"],
    [1440, "light"],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme });
    await page.goto("/explore/screener");
    await expect(page.getByRole("table")).toBeVisible();
    await expect(
      page.getByText("Synthetic example data").first(),
    ).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await checkAxe(page);
  }
  await page.getByRole("button", { name: "Save screen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Save screen" });
  await expect(dialog.getByRole("link", { name: "Sign in" })).toHaveAttribute(
    "href",
    /next=%2Fexplore%2Fscreener/,
  );
  await checkAxe(page);
});

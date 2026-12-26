import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const homeApi = "**/api/v1/research/home?market=*";
const demo = { data_mode: "synthetic", is_demo: true };
const instrument_id = "4880d4ce-81ca-4411-84c6-e1b736f71727";

function snapshot(market: "US" | "IN") {
  const india = market === "IN";
  const currency = india ? "INR" : "USD";
  return {
    ...demo,
    market,
    sample: {
      listing: {
        ...demo,
        instrument_id,
        market,
        issuer_name: india
          ? "Synthetic Monsoon Textiles"
          : "Synthetic Maple Grid",
        symbol: india ? "SYNTH&M" : "SYNTH",
        timezone: india ? "Asia/Kolkata" : "America/New_York",
        currency,
      },
      quote: {
        ...demo,
        instrument_id,
        currency,
        price: "101.00000001",
        availability: "available",
        freshness: india ? "stale" : "eod",
        as_of: india ? "2024-07-03T10:00:00Z" : "2024-07-03T17:00:00Z",
        source: {
          feed_scope: "synthetic",
          source_ref: `finfetch:synthetic:financial:v1:${market}`,
        },
      },
    },
  };
}

test("Home switches market by keyboard and Search opens in that scope", async ({
  page,
}) => {
  for (const market of ["US", "IN"] as const) {
    await page.route(`**/api/v1/research/home?market=${market}`, (route) =>
      route.fulfill({ json: snapshot(market) }),
    );
  }
  await page.setViewportSize({ width: 320, height: 850 });
  await page.goto("/");
  const main = page.getByRole("main");
  const us = main.getByRole("radio", { name: "US" });
  const india = main.getByRole("radio", { name: "India" });
  const sample = main.getByRole("region", { name: "Synthetic example" });
  await expect(us).toBeChecked();
  await expect(sample).toContainText("USD 101.00000001");
  await expect(sample).toContainText("Latest demo close");
  await expect(sample).toContainText("13:00 GMT-4");
  await us.focus();
  await page.keyboard.press("ArrowRight");
  await expect(india).toBeChecked();
  await expect(india).toBeFocused();
  await expect(main.getByRole("status")).toContainText("India");
  await expect(sample).toContainText("INR 101.00000001");
  await expect(sample).toContainText("Stale demo close");
  await expect(sample).toContainText("15:30 GMT+5:30");
  await expect(main.getByText("Synthetic Maple Grid")).toHaveCount(0);

  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await expect(page.locator("html")).toHaveCSS("color-scheme", colorScheme);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(320);
    const result = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(result.violations).toEqual([]);
  }

  const trigger = main.getByRole("button", {
    name: "Search companies",
    exact: true,
  });
  await trigger.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Search companies" });
  await expect(dialog.getByText("Market: India")).toBeVisible();
  const field = dialog.getByRole("searchbox", {
    name: "Company name or ticker",
  });
  await expect(field).toBeFocused();
  await field.fill("SYNTH&M");
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await page.getByRole("button", { name: "Search companies in India" }).click();
  await expect(field).toHaveValue("SYNTH&M");
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Search companies in India" }),
  ).toBeFocused();
});

test("Home clears the prior sample while loading and retries an outage", async ({
  page,
}) => {
  await page.route("**/api/v1/research/home?market=US", (route) =>
    route.fulfill({ json: snapshot("US") }),
  );
  let release = () => {};
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/v1/research/home?market=IN", (route) =>
    route.fulfill({ status: 404 }),
  );
  await page.route(
    "**/api/v1/research/home?market=IN",
    async (route) => {
      await pending;
      await route.fulfill({ status: 503 });
    },
    { times: 1 },
  );
  await page.goto("/");
  const main = page.getByRole("main");
  const sample = main.getByRole("region", { name: "Synthetic example" });
  const status = main.getByRole("status");
  await expect(sample).toBeVisible();
  await main.getByRole("radio", { name: "India" }).press("Space");
  try {
    await expect(status).toContainText("Checking market data");
    await expect(sample).toHaveCount(0);
  } finally {
    release();
  }
  await expect(status).toContainText("Couldn’t load market data");
  await expect(
    main.getByRole("button", { name: "Search companies" }),
  ).toBeEnabled();
  const retry = main.getByRole("button", { name: "Retry" });
  await retry.focus();
  await page.keyboard.press("Enter");
  await expect(status).toContainText(
    "India · Market status and prices unavailable",
  );
  await expect(status).toBeFocused();
  await expect(sample).toHaveCount(0);
});

test("Home refuses a wrong-market or non-synthetic snapshot", async ({
  page,
}) => {
  await page.route(homeApi, (route) =>
    route.fulfill({
      json: route.request().url().endsWith("=US")
        ? snapshot("IN")
        : { ...snapshot("IN"), data_mode: "real", is_demo: false },
    }),
  );
  await page.goto("/");
  const main = page.getByRole("main");
  const status = main.getByRole("status");
  await expect(status).toContainText(
    "United States · Couldn’t load market data",
  );
  await main.getByRole("radio", { name: "India" }).press("Space");
  await expect(status).toContainText("India · Couldn’t load market data");
  await expect(
    main.getByRole("region", { name: "Synthetic example" }),
  ).toHaveCount(0);
});

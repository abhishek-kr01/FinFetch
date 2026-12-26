import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const demo = { data_mode: "synthetic", is_demo: true };
const maple = {
  ...demo,
  instrument_id: "00000000-0000-4000-8000-000000000001",
  issuer_id: "00000000-0000-4000-8000-000000000011",
  market: "US",
  issuer_name: "Synthetic Maple Grid",
  symbol: "SYNTH",
  exchange_mic: "XNAS",
  currency: "USD",
  kind: "equity",
  source_ref: "finfetch:synthetic:catalog:v1:US",
};
const birch = {
  ...maple,
  instrument_id: "00000000-0000-4000-8000-000000000002",
  issuer_id: "00000000-0000-4000-8000-000000000012",
  issuer_name: "Synthetic Birch Supply",
  exchange_mic: "XNYS",
};
const monsoon = {
  ...maple,
  instrument_id: "00000000-0000-4000-8000-000000000003",
  issuer_id: "00000000-0000-4000-8000-000000000013",
  market: "IN",
  issuer_name: "Synthetic Monsoon Textiles",
  symbol: "SYNTH&M",
  exchange_mic: "XNSE",
  currency: "INR",
  source_ref: "finfetch:synthetic:catalog:v1:IN",
};

function directory(items: (typeof maple)[], next_cursor: string | null = null) {
  return { ...demo, items, next_cursor, reason: null };
}

async function scan(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations).toEqual([]);
}

test("watchlist actions distinguish listing venues and Escape restores focus inside Search", async ({
  page,
}) => {
  await page.route("**/api/v1/instruments?*", (route) =>
    route.fulfill({
      json: directory([
        maple,
        { ...maple, instrument_id: birch.instrument_id, exchange_mic: "XNYS" },
      ]),
    }),
  );
  await page.goto("/");
  const trigger = page.getByRole("button", { name: "Search companies in US" });
  await trigger.click();
  const search = page.getByRole("dialog", { name: "Search companies" });
  await search.getByRole("searchbox").fill("Maple");
  const nasdaq = search.getByRole("button", {
    name: "Add to watchlist: Synthetic Maple Grid (SYNTH, Nasdaq)",
  });
  await expect(nasdaq).toBeVisible();
  await expect(
    search.getByRole("button", {
      name: "Add to watchlist: Synthetic Maple Grid (SYNTH, NYSE)",
    }),
  ).toBeVisible();
  await nasdaq.click();
  const add = page.getByRole("dialog", { name: "Add to watchlist" });
  await expect(add.getByRole("link", { name: "Sign in" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(add).toBeHidden();
  await expect(nasdaq).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(search).toBeHidden();
  await expect(trigger).toBeFocused();
});

test("Explore paginates, resets cursors and keeps market and exchange isolated", async ({
  page,
}) => {
  await page.route("**/api/v1/instruments?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    if (params.get("market") === "IN") {
      expect(params.get("cursor")).toBeNull();
      expect(params.get("exchange")).toBeNull();
      return route.fulfill({ json: directory([monsoon]) });
    }
    if (params.get("q") === "Birch" || params.get("exchange") === "XNYS") {
      expect(params.get("cursor")).toBeNull();
      return route.fulfill({ json: directory([birch]) });
    }
    if (params.has("cursor")) {
      expect(params.get("cursor")).toBe(maple.instrument_id);
      return route.fulfill({ json: directory([birch]) });
    }
    return route.fulfill({ json: directory([maple], maple.instrument_id) });
  });
  await page.goto("/explore");
  const main = page.getByRole("main");
  const rows = main.getByRole("list", { name: "Company listings" });
  await expect(rows.getByRole("link")).toHaveCount(1);
  await main.getByRole("button", { name: "Load more" }).click();
  await expect(rows.getByRole("link")).toHaveCount(2);
  await expect(main.getByRole("status")).toBeFocused();
  await main.getByLabel("Exchange", { exact: true }).selectOption("XNYS");
  await expect(page).toHaveURL(/exchange=XNYS/);
  await expect(rows.getByRole("link")).toHaveCount(1);
  await expect(rows.getByRole("link")).toContainText("Synthetic Birch Supply");
  await main.getByRole("radio", { name: "India" }).press("Space");
  await expect(page).toHaveURL(/\/explore\?market=IN$/);
  await expect(rows.getByRole("link")).toContainText("INR");
  await expect(rows.getByText("Synthetic Birch Supply")).toHaveCount(0);
  await expect(main.getByLabel("Exchange", { exact: true })).toHaveValue("");
  await page.goBack();
  await expect(rows.getByRole("link")).toContainText("Synthetic Birch Supply");
  await expect(main.getByLabel("Exchange", { exact: true })).toHaveValue(
    "XNYS",
  );
  await main.getByLabel("Company name or ticker").fill("Birch");
  await main.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page).toHaveURL(/q=Birch/);
  await main.getByRole("button", { name: "Reset filters" }).click();
  await expect(page).toHaveURL(/\/explore\?market=US$/);
  await expect(main.getByLabel("Company name or ticker")).toHaveValue("");
  await expect(rows.getByRole("link")).toContainText("Synthetic Maple Grid");
});

test("global Search disambiguates, hands off safely and revalidates recent views", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 884 });
  await page.route("**/api/v1/instruments?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    return route.fulfill({
      json: directory(
        params.get("market") === "US" ? [maple, birch] : [monsoon],
      ),
    });
  });
  await page.route(
    `**/api/v1/instruments/${birch.instrument_id}?market=US`,
    (route) => route.fulfill({ json: birch }),
  );
  await page.goto("/");
  const trigger = page.getByRole("button", { name: "Search companies in US" });
  await trigger.click();
  const dialog = page.getByRole("dialog");
  const field = dialog.getByRole("searchbox");
  await expect(field).toBeFocused();
  await field.fill("synth");
  const matching = dialog.getByRole("region", { name: "Matching companies" });
  await expect(matching.getByRole("link")).toHaveCount(2);
  await field.press("ArrowDown");
  await expect(
    matching.getByRole("link", { name: /Maple Grid.*Nasdaq/ }),
  ).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(
    matching.getByRole("link", { name: /Birch Supply.*NYSE/ }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(
    new RegExp(`/companies/${birch.instrument_id}\\?market=US`),
  );
  await expect(
    page.getByRole("heading", { name: "Synthetic Birch Supply" }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Search companies in US" }).click();
  const recent = dialog.getByRole("region", { name: "Recent views" });
  await expect(
    recent.getByRole("link", { name: /Birch Supply.*NYSE/ }),
  ).toBeVisible();
  await field.fill("a & b");
  await field.press("Enter");
  await expect(page).toHaveURL(/\/explore\?market=US&q=a\+%26\+b$/);
  await expect(page.getByRole("main").getByRole("searchbox")).toHaveValue(
    "a & b",
  );
  await page.getByRole("radio", { name: "India" }).press("Space");
  await page.getByRole("button", { name: "Search companies in India" }).click();
  await expect(
    dialog.getByRole("region", { name: "Recent views" }),
  ).toHaveCount(0);
  await field.fill("synth&m");
  await expect(matching.getByRole("link")).toContainText("INR");
  await expect(matching.getByText("Synthetic Birch Supply")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Search companies in India" }),
  ).toBeFocused();
});

test("a permuted detail response cannot replace the selected listing", async ({
  page,
}) => {
  await page.route(
    `**/api/v1/instruments/${birch.instrument_id}?market=US`,
    (route) => route.fulfill({ json: maple }),
  );
  await page.goto(`/companies/${birch.instrument_id}?market=US`);
  const main = page.getByRole("main");
  await expect(main.getByRole("status")).toContainText(
    "Couldn’t load this listing",
  );
  await expect(main.getByText("Synthetic Maple Grid")).toHaveCount(0);
  await expect(
    main.getByRole("link", { name: "Back to Explore" }),
  ).toBeVisible();
});

test("Explore refuses mismatched rows and distinguishes retry, empty and unavailable", async ({
  page,
}) => {
  let stage = 0;
  await page.route("**/api/v1/instruments?*", (route) => {
    stage += 1;
    if (stage === 1) return route.fulfill({ json: directory([monsoon]) });
    if (stage === 2) return route.fulfill({ json: directory([]) });
    return route.fulfill({
      json: { ...directory([]), reason: "rights_unavailable" },
    });
  });
  await page.goto("/explore?q=maple&exchange=XNAS");
  const main = page.getByRole("main");
  const status = main.getByRole("status");
  await expect(status).toContainText("Couldn’t load");
  await expect(main.getByText("Synthetic Monsoon Textiles")).toHaveCount(0);
  await main.getByRole("button", { name: "Retry" }).press("Enter");
  await expect(status).toContainText("No listings match");
  await expect(main.getByLabel("Company name or ticker")).toHaveValue("maple");
  await expect(main.getByLabel("Exchange", { exact: true })).toHaveValue(
    "XNAS",
  );
  await main.getByRole("button", { name: "Reset filters" }).click();
  await expect(status).toContainText("unavailable");
  await expect(
    main.getByRole("list", { name: "Company listings" }),
  ).toHaveCount(0);
});

for (const width of [320, 390, 768, 1440]) {
  test(`Explore and Search reflow and pass axe at ${width}px`, async ({
    page,
  }, info) => {
    await page.setViewportSize({ width, height: 884 });
    await page.route("**/api/v1/instruments?*", (route) =>
      route.fulfill({ json: directory([maple, birch]) }),
    );
    await page.goto("/explore");
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await expect(
        page.getByRole("main").getByText("Synthetic Maple Grid"),
      ).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      await scan(page);
      if (width === 390 || width === 1440) {
        await page.screenshot({
          path: info.outputPath(`explore-${colorScheme}.png`),
        });
      }
      await page
        .getByRole("button", { name: "Search companies in US" })
        .click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("searchbox").fill("synth");
      await expect(dialog.getByText("Synthetic Maple Grid")).toBeVisible();
      await scan(page);
      if (width === 390 || width === 1440) {
        await page.screenshot({
          path: info.outputPath(`search-${colorScheme}.png`),
        });
      }
      await page.keyboard.press("Escape");
    }
  });
}

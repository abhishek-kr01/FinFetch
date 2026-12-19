import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const demo = { data_mode: "synthetic", is_demo: true };
const stamp = "2024-07-05T20:00:00Z";
const uid = (number: number) =>
  `00000000-0000-4000-8000-${String(number).padStart(12, "0")}`;
const maple = {
  ...demo,
  instrument_id: uid(1),
  issuer_id: uid(11),
  issuer_name: "Synthetic Maple Grid",
  symbol: "SYNTH",
  market: "US",
  exchange_mic: "XNAS",
  currency: "USD",
  kind: "equity",
  source_ref: "finfetch:synthetic:catalog:v1:US",
};
const birch = {
  ...maple,
  instrument_id: uid(2),
  issuer_id: uid(12),
  issuer_name: "Synthetic Birch Supply",
  exchange_mic: "XNYS",
};
const monsoon = {
  ...maple,
  instrument_id: uid(3),
  issuer_id: uid(13),
  issuer_name: "Synthetic Monsoon Textiles",
  symbol: "SYNTH&M",
  market: "IN",
  exchange_mic: "XNSE",
  currency: "INR",
  source_ref: "finfetch:synthetic:catalog:v1:IN",
};
const all = [maple, birch, monsoon];
const sources = [
  {
    id: uid(40),
    dataset_id: uid(41),
    rights_version: 1,
    feed_scope: "synthetic",
    source_ref: "finfetch:synthetic:financial:v1",
    revision: 1,
    published_at: stamp,
    retrieved_at: stamp,
    revalidated_at: null,
  },
];

function cell(row: typeof maple, metric: string) {
  const end = row.market === "US" ? "2024-03-31" : "2024-02-29";
  const instant = ["assets", "liabilities", "equity"].includes(metric);
  return {
    value:
      metric === "net_margin"
        ? "-0.042"
        : metric === "net_income"
          ? "-772800.00000000"
          : metric === "operating_cash_flow"
            ? null
            : "18400000.00000000",
    unit: metric === "net_margin" ? "ratio" : "currency",
    currency: row.currency,
    period_start: instant
      ? null
      : row.market === "US"
        ? "2023-04-01"
        : "2023-03-01",
    period_end: end,
    basis: row.market === "US" ? "us_gaap" : "ind_as",
    sources,
    filing: {
      accession: "demo-comparison",
      form: "annual",
      period_end: end,
      published_at: stamp,
      retrieved_at: stamp,
      revision: 1,
      source_ref: sources[0]!.source_ref,
      amends_accession: null,
      amends_revision: null,
    },
    reason: metric === "operating_cash_flow" ? "missing_input" : null,
  };
}

async function mock(page: Page) {
  await page.route("**/api/v1/instruments?*", (route) => {
    const market = new URL(route.request().url()).searchParams.get("market");
    return route.fulfill({
      json: {
        ...demo,
        items: all.filter((row) => row.market === market),
        next_cursor: null,
        reason: null,
      },
    });
  });
  await page.route("**/api/v1/instruments/*?*", (route) => {
    const id = new URL(route.request().url()).pathname.split("/").at(-1);
    const row = all.find((item) => item.instrument_id === id);
    return row ? route.fulfill({ json: row }) : route.fulfill({ status: 404 });
  });
  await page.route("**/api/v1/research/compare", (route) => {
    const spec = route.request().postDataJSON() as {
      listings: { market: string; instrument_id: string }[];
      metrics: string[];
      performance: boolean;
    };
    expect(spec.listings.length).toBeGreaterThanOrEqual(2);
    expect(spec.listings.length).toBeLessThanOrEqual(5);
    const columns = spec.listings.map((selection) => {
      const row = all.find(
        (item) =>
          item.instrument_id === selection.instrument_id &&
          item.market === selection.market,
      );
      return {
        selection,
        listing: row ?? null,
        cells: row
          ? Object.fromEntries(
              spec.metrics.map((metric) => [metric, cell(row, metric)]),
            )
          : {},
        shared_issuer: false,
        reason: row ? null : "listing_or_rights_unavailable",
      };
    });
    const mixed = new Set(columns.map((col) => col.selection.market)).size > 1;
    return route.fulfill({
      json: {
        ...demo,
        as_of: stamp,
        columns,
        warnings: mixed
          ? ["currency", "basis", "period", "partial"]
          : ["partial"],
        performance: spec.performance
          ? {
              adjustment: "split_adjusted",
              start: null,
              through: null,
              series: [],
              reason: "insufficient_compatible_history_or_rights",
            }
          : null,
      },
    });
  });
}

async function scan(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(result.violations).toEqual([]);
}

test("adds and replaces distinct listings across markets, discloses context and recovers from missing charts", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/explore?market=US");
  await page.getByRole("link", { name: "Compare companies" }).click();
  await expect(
    page.getByText("Select at least two companies to compare."),
  ).toBeVisible();
  const add = page.getByRole("button", { name: "Add company", exact: true });
  await add.click();
  const picker = page.getByRole("dialog", { name: "Add company" });
  await picker
    .getByRole("button", { name: "Select Synthetic Maple Grid on Nasdaq" })
    .click();
  await expect(page.getByText("1 of 5 listings selected")).toBeVisible();
  await add.click();
  await expect(
    picker.getByRole("button", {
      name: "Already selected Synthetic Maple Grid on Nasdaq",
    }),
  ).toBeDisabled();
  await picker.getByRole("radio", { name: "India" }).press("Space");
  await picker
    .getByRole("button", { name: "Select Synthetic Monsoon Textiles on NSE" })
    .click();
  const table = page.getByRole("table", {
    name: "Annual financial comparison",
  });
  await expect(table).toBeVisible();
  await expect(page.getByText("Financial reporting differs")).toBeVisible();
  await expect(table.getByText("USD millions", { exact: false })).toBeVisible();
  await expect(table.getByText("INR crore", { exact: false })).toBeVisible();
  await expect(table.getByText("-4.20%", { exact: true })).toHaveCount(2);
  await page.getByText("Balance sheet (as-of date)", { exact: true }).click();
  await expect(
    page.getByRole("table", { name: "Balance sheet comparison" }),
  ).toBeVisible();
  await page.getByText("Sources and revisions", { exact: true }).click();
  await expect(
    page.getByText("demo-comparison", { exact: false }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Show performance" }).click();
  await expect(
    page.getByText("Performance chart unavailable.", { exact: false }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Replace listing 2" }).click();
  const replace = page.getByRole("dialog", { name: "Replace company" });
  await replace.getByRole("radio", { name: "US" }).press("Space");
  await replace
    .getByRole("button", { name: "Select Synthetic Birch Supply on NYSE" })
    .click();
  await expect(
    table.getByRole("link", { name: "Synthetic Birch Supply" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Remove listing 2" }).click();
  await expect(page.getByText("1 of 5 listings selected")).toBeVisible();
  await expect(table).not.toBeVisible();
});

test("comparison reflows in both themes, restores picker focus and saves the ordered specification", async ({
  page,
}) => {
  await mock(page);
  await page.route("**/api/v1/auth/context", (route) =>
    route.fulfill({
      json: {
        fixtures: true,
        csrf: "b".repeat(64),
        session_scope: uid(17),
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
  await page.route("**/api/v1/research/saved-comparisons", (route) => {
    const body = route.request().postDataJSON();
    expect(body.title).toBe("Annual peers");
    expect(
      body.spec.listings.map(
        (item: { instrument_id: string }) => item.instrument_id,
      ),
    ).toEqual([maple.instrument_id, monsoon.instrument_id]);
    expect(route.request().headers()["x-finfetch-csrf"]).toBe("b".repeat(64));
    return route.fulfill({ status: 201, json: { ...body, id: uid(30) } });
  });
  const params = new URLSearchParams({
    market: "US",
    listings: `US:${maple.instrument_id},IN:${monsoon.instrument_id}`,
  });
  for (const [width, colorScheme] of [
    [320, "light"],
    [390, "dark"],
    [768, "light"],
    [1440, "dark"],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme });
    await page.goto(`/compare?${params}`);
    await expect(
      page.getByRole("table", { name: "Annual financial comparison" }),
    ).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await scan(page);
  }
  const add = page.getByRole("button", { name: "Add company", exact: true });
  await add.click();
  await expect(page.getByRole("dialog", { name: "Add company" })).toBeVisible();
  await scan(page);
  await page.keyboard.press("Escape");
  await expect(add).toBeFocused();
  const save = page.getByRole("button", {
    name: "Save comparison",
    exact: true,
  });
  await save.click();
  const dialog = page.getByRole("dialog", { name: "Save comparison" });
  await dialog.getByLabel("Comparison name").fill("Annual peers");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(dialog.getByText("Comparison saved.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(save).toBeFocused();
});

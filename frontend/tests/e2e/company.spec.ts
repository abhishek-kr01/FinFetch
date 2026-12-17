import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const listingId = "00000000-0000-4000-8000-000000000021";
const issuerId = "00000000-0000-4000-8000-000000000022";
const demo = { data_mode: "synthetic", is_demo: true };
const sourceRef = "finfetch:synthetic:financial:v1";
const filing = {
  accession: "demo-amended",
  form: "annual-amended",
  period_end: "2024-03-31",
  published_at: "2024-06-10T18:00:00Z",
  retrieved_at: "2026-12-17T10:00:00Z",
  revision: 1,
  source_ref: sourceRef,
  amends_accession: "demo-original",
  amends_revision: 1,
};

function version(market: "US" | "IN") {
  return {
    filing,
    period_start: "2023-04-01",
    period_end: "2024-03-31",
    fiscal_year: 2024,
    fiscal_quarter: null,
    basis: market === "US" ? "us_gaap" : "ind_as",
    currency: market === "US" ? "USD" : "INR",
    rows: { revenue: "12100000.00000001", net_income: "2420000.00000000" },
  };
}

async function mockCompany(page: Page, market: "US" | "IN") {
  const current = version(market);
  await page.route(
    `**/api/v1/instruments/${listingId}?market=${market}`,
    (route) =>
      route.fulfill({
        json: {
          ...demo,
          instrument_id: listingId,
          issuer_id: issuerId,
          market,
          issuer_name:
            market === "US"
              ? "Synthetic Maple Grid"
              : "Synthetic Monsoon Textiles",
          symbol: market === "US" ? "SYNTH" : "SYNTH&M",
          exchange_mic: market === "US" ? "XNAS" : "XNSE",
          currency: current.currency,
          kind: "equity",
          source_ref: sourceRef,
        },
      }),
  );
  await page.route(`**/api/v1/instruments/${listingId}/quote?*`, (route) =>
    route.fulfill({ status: 404 }),
  );
  await page.route(
    `**/api/v1/companies/${issuerId}/statements/*?*`,
    (route) => {
      const url = new URL(route.request().url());
      const statement = url.pathname.split("/").at(-1);
      const cadence = url.searchParams.get("cadence");
      expect(url.searchParams.get("market")).toBe(market);
      const original = {
        ...current,
        filing: {
          ...filing,
          accession: "demo-original",
          form: "annual",
          published_at: "2024-05-08T18:00:00Z",
          amends_accession: null,
          amends_revision: null,
        },
        rows: { revenue: "12000000.00000001", net_income: "3000000.00000000" },
      };
      const latest =
        cadence === "quarter"
          ? statement === "income"
            ? {
                ...original,
                period_start: "2024-01-01",
                fiscal_quarter: 4,
                rows: { revenue: "3000000", net_income: null },
              }
            : null
          : statement === "balance"
            ? {
                ...current,
                period_start: null,
                rows: {
                  assets: "18000000",
                  liabilities: "6000000",
                  equity: "12000000",
                },
              }
            : statement === "cash-flow"
              ? {
                  ...current,
                  rows: {
                    operating_cash_flow: "3000000",
                    investing_cash_flow: "-1000000",
                    financing_cash_flow: "0.00000000",
                  },
                }
              : current;
      return route.fulfill({
        json: {
          ...demo,
          issuer_id: issuerId,
          market,
          statement,
          cadence,
          latest,
          original:
            cadence === "annual" && statement === "income" ? original : null,
          reason: latest ? null : "no_permitted_facts",
        },
      });
    },
  );
  await page.route(`**/api/v1/companies/${issuerId}/metrics?*`, (route) =>
    route.fulfill({
      json: {
        ...demo,
        issuer_id: issuerId,
        market,
        period: current,
        values: [
          {
            formula: "net_margin",
            formula_version: "1.0.0",
            unit: "ratio",
            value: "0.199999999999999834710743801653029164674544",
            reason: null,
          },
        ],
      },
    }),
  );
}

test("Company research keeps filing periods, revisions and the exact listing", async ({
  page,
}) => {
  await mockCompany(page, "US");
  await page.goto(`/companies/${listingId}?market=US`);
  const main = page.getByRole("main");
  await expect(main.getByText("Price unavailable.")).toBeVisible();
  await expect(
    main.getByRole("region", { name: "Annual financial summary" }),
  ).toContainText("12.10");
  await main.getByRole("link", { name: "Open Financials" }).click();
  await expect(page).toHaveURL(
    `/companies/${listingId}?market=US&view=financials`,
  );
  const table = main.getByRole("table");
  await expect(table.getByRole("row", { name: /Revenue/ })).toContainText(
    "12.10",
  );
  await main.getByText("Source and revisions").press("Enter");
  await expect(main.getByText("10 Jun 2024 (UTC)")).toBeVisible();
  await main.getByRole("link", { name: "View original filing" }).click();
  await expect(table.getByRole("row", { name: /Revenue/ })).toContainText(
    "12.00",
  );
  await expect(
    main.getByText("Original filing", { exact: true }),
  ).toBeVisible();
  await main.getByRole("link", { name: "Quarterly" }).click();
  await expect(main.getByText(/Q4 FY2024/)).toBeVisible();
  await expect(table.getByRole("row", { name: /Net income/ })).toContainText(
    "Unavailable",
  );
  await main.getByRole("link", { name: "Balance Sheet" }).click();
  await expect(
    main.getByText("This statement is unavailable for the selected period."),
  ).toBeVisible();
  await main.getByRole("link", { name: "Annual" }).click();
  await expect(main.getByText("As of 31 Mar 2024")).toBeVisible();
  await expect(table.getByRole("row", { name: /Total assets/ })).toContainText(
    "18.00",
  );
  await main.getByRole("link", { name: "Cash Flow" }).click();
  await expect(table.getByRole("row", { name: /Investing/ })).toContainText(
    "-1.00",
  );
  await expect(table.getByRole("row", { name: /Financing/ })).toContainText(
    "0.00",
  );
  await main.getByRole("link", { name: "Analysis" }).click();
  await expect(main.getByText("20.0%")).toBeVisible();
  await main.getByText("How it’s calculated").press("Enter");
  await expect(main.getByText("Formula version 1.0.0")).toBeVisible();
  await expect(
    main.getByText("Listing currency USD", { exact: false }),
  ).toBeVisible();
});

test("Company analysis rejects a wrong issuer and allows retry", async ({
  page,
}) => {
  await mockCompany(page, "IN");
  await page.route(
    `**/api/v1/companies/${issuerId}/metrics?*`,
    (route) =>
      route.fulfill({
        json: {
          ...demo,
          issuer_id: listingId,
          market: "IN",
          period: null,
          values: [
            {
              formula: "net_margin",
              formula_version: "1.0.0",
              unit: "ratio",
              value: null,
              reason: "missing_input",
            },
          ],
        },
      }),
    { times: 1 },
  );
  await page.goto(`/companies/${listingId}?market=IN&view=analysis`);
  const main = page.getByRole("main");
  await expect(main.getByRole("status")).toContainText(
    "Couldn’t load net margin.",
  );
  await main.getByRole("button", { name: "Retry" }).press("Enter");
  await expect(main.getByText("20.0%")).toBeVisible();
  await expect(
    main.getByText(/Consolidated Ind AS.*Reporting currency INR/),
  ).toBeVisible();
});

for (const width of [320, 390, 768, 1440]) {
  test(`Company Research reflows and passes axe at ${width}px`, async ({
    page,
  }, info) => {
    await page.setViewportSize({ width, height: 930 });
    await mockCompany(page, "IN");
    await page.goto(`/companies/${listingId}?market=IN`);
    const main = page.getByRole("main");
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      for (const view of ["Overview", "Financials", "Analysis"]) {
        await main.getByRole("link", { name: view, exact: true }).click();
        await expect(
          main.getByRole("heading", { name: "Synthetic Monsoon Textiles" }),
        ).toBeVisible();
        await expect(main.getByText(/Consolidated Ind AS.*INR/)).toBeVisible();
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth),
        ).toBe(width);
        const audit = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          .analyze();
        expect(audit.violations).toEqual([]);
        if (width === 390 || width === 1440) {
          await page.screenshot({
            path: info.outputPath(`${view.toLowerCase()}-${colorScheme}.png`),
          });
        }
      }
    }
  });
}

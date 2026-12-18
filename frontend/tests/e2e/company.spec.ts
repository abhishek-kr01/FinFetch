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
  await page.route(`**/api/v1/instruments/${listingId}/chart?*`, (route) =>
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

async function mockChart(
  page: Page,
  market: "US" | "IN",
  permission: () =>
    "allowed" | "derive-denied" | "storage-denied" | "study-error" = () =>
    "allowed",
  single = false,
  delayStudy?: () => Promise<void>,
) {
  const currency = market === "US" ? "USD" : "INR";
  const source = {
    id: listingId,
    dataset_id: issuerId,
    rights_version: 1,
    feed_scope: "synthetic",
    source_ref: sourceRef,
    revision: 1,
    published_at: "2024-06-27T17:00:00Z",
    retrieved_at: filing.retrieved_at,
  };
  await page.route(
    `**/api/v1/instruments/${listingId}/chart?*`,
    async (route) => {
      const url = new URL(route.request().url());
      expect(url.searchParams.get("market")).toBe(market);
      const basis = url.searchParams.get("adjustment");
      const study = url.searchParams.get("study");
      const oscillator = url.searchParams.get("oscillator");
      const right = permission();
      if (
        right === "study-error" &&
        (study !== "none" || oscillator !== "none")
      )
        return route.fulfill({ status: 503 });
      const calculation = (
        formula: string,
        value: string,
        unit = "currency",
      ) => ({ formula, value, unit, formula_version: "1.0.0", reason: null });
      const points = Array.from({ length: 8 }, (_, i) => {
        const trading_date = `2024-06-${String(i + 20).padStart(2, "0")}`;
        const status =
          i === 2
            ? "closed"
            : i === 4 || (single && i !== 7)
              ? "missing"
              : i === 5
                ? "unknown"
                : "observed";
        const observation =
          status === "observed"
            ? {
                trading_date,
                currency,
                open: "49.5",
                high: "52",
                low: "49",
                close: i === 7 ? "50.50000001" : "50",
                starts_at: `${trading_date}T13:30:00Z`,
                ends_at: `${trading_date}T17:00:00Z`,
                source,
              }
            : null;
        const studies =
          observation && basis === "split_adjusted" && right !== "derive-denied"
            ? [
                ...(study === "sma"
                  ? [
                      single
                        ? {
                            ...calculation("sma", "0"),
                            value: null,
                            reason: "insufficient_history",
                          }
                        : calculation("sma", "49.75"),
                    ]
                  : []),
                ...(oscillator === "rsi"
                  ? [calculation("rsi", "56", "index")]
                  : []),
              ]
            : [];
        return {
          trading_date,
          status,
          observation,
          volume_exact:
            observation && basis === "raw" ? "9007199254740993" : null,
          studies,
          change: null,
        };
      });
      if (delayStudy && study !== "none") await delayStudy();
      return route.fulfill({
        json: {
          ...demo,
          instrument_id: listingId,
          market,
          adjustment: basis,
          as_of: "2024-06-27T20:00:00Z",
          start: "2024-06-20",
          through: "2024-06-27",
          study,
          oscillator,
          points: right === "storage-denied" ? [] : points,
          reason:
            right === "storage-denied"
              ? "instrument_or_rights_unavailable"
              : null,
          calculation_reason:
            right === "derive-denied"
              ? "rights_unavailable"
              : basis === "raw"
                ? "split_adjusted_required"
                : null,
          actions:
            right === "storage-denied"
              ? []
              : [
                  {
                    event_id: "fixture-event",
                    kind: "cash_dividend",
                    trading_date: "2024-06-21",
                    ex_date: "2024-06-21",
                    effective_date: "2024-06-21",
                    factor_or_amount: "0.25",
                    currency,
                    source,
                  },
                  {
                    event_id: "fixture-missing-split",
                    kind: "split",
                    trading_date: "2024-06-24",
                    ex_date: "2024-06-24",
                    effective_date: "2024-06-24",
                    factor_or_amount: "2",
                    currency: null,
                    source,
                  },
                  {
                    event_id: "fixture-missing-dividend",
                    kind: "cash_dividend",
                    trading_date: "2024-06-24",
                    ex_date: "2024-06-24",
                    effective_date: "2024-06-24",
                    factor_or_amount: "0.5",
                    currency,
                    source,
                  },
                ],
        },
      });
    },
  );
}

test("Price history controls, exact values, indicator selection and event disclosure", async ({
  page,
}) => {
  await mockCompany(page, "US");
  await mockChart(page, "US");
  await page.goto(`/companies/${listingId}?market=US`);
  const chart = page.getByRole("region", { name: "Price history" });
  await expect(chart.getByText("50.50000001 USD").first()).toBeVisible();
  await expect(chart.locator("canvas").first()).toBeVisible();
  await chart.getByText("Indicators", { exact: true }).click();
  await expect(chart.getByLabel("Price overlay")).toHaveValue("none");
  await expect(chart.getByLabel("Separate indicator")).toHaveValue("none");
  await chart.getByLabel("Price overlay").selectOption("sma");
  await expect(chart.getByText("SMA 20 · 49.7500 USD")).toBeVisible();
  await chart.getByLabel("Separate indicator").selectOption("rsi");
  await expect(
    chart.getByText("Wilder RSI 14 · 56.0000 (index)"),
  ).toBeVisible();
  await chart.getByRole("button", { name: "Candles" }).press("Enter");
  await expect(chart.getByRole("button", { name: "Candles" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  for (const name of ["Zoom in", "Zoom out", "Pan left", "Pan right", "Reset"])
    await chart.getByRole("button", { name, exact: true }).press("Enter");
  await chart.getByText("View data table (OHLCV)").press("Enter");
  await chart.getByRole("button", { name: "1W", exact: true }).press("Enter");
  await expect(chart.getByRole("row", { name: /20 Jun 2024/ })).toHaveCount(0);
  await chart.getByRole("button", { name: "All", exact: true }).press("Enter");
  await expect(chart.getByRole("row", { name: /20 Jun 2024/ })).toBeVisible();
  await chart.getByRole("button", { name: /Previous session/ }).press("Enter");
  await expect(chart.getByText("26 Jun 2024 · Observed")).toBeVisible();
  await chart.getByRole("button", { name: /Next session/ }).press("Enter");
  await expect(chart.getByText("27 Jun 2024 · Observed")).toBeVisible();
  await expect(chart.getByRole("row", { name: /24 Jun 2024/ })).toContainText(
    "Missing session",
  );
  await expect(chart.getByRole("row", { name: /25 Jun 2024/ })).toContainText(
    "Calendar unknown",
  );
  await expect(chart.getByRole("row", { name: /22 Jun 2024/ })).toContainText(
    "Market closed",
  );
  await chart.getByText(/Corporate actions/).click();
  await chart.getByRole("button", { name: /21 Jun 2024 · Dividend/ }).click();
  await expect(chart.getByText("Cash dividend 0.25 USD")).toBeVisible();
  await expect(chart.getByText("21 Jun 2024 · Observed")).toBeVisible();
  await chart.getByRole("button", { name: "Dismiss event details" }).click();
  await expect(
    chart.getByRole("button", { name: /21 Jun 2024 · Dividend/ }),
  ).toBeFocused();
  await chart.getByLabel("Price basis").selectOption("raw");
  await expect(
    chart.getByText(/Synthetic historical data · Unadjusted/),
  ).toBeVisible();
  await chart.getByText("View data table (OHLCV)").click();
  await expect(
    chart.getByRole("table").getByText("9007199254740993").first(),
  ).toBeVisible();
});

test("A delayed authorized indicator response cannot outlive a denied base refresh", async ({
  page,
}) => {
  let rights: "allowed" | "derive-denied" = "allowed";
  let release!: () => void;
  let started!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  const requesting = new Promise<void>((resolve) => {
    started = resolve;
  });
  await mockCompany(page, "US");
  await mockChart(
    page,
    "US",
    () => rights,
    false,
    async () => {
      started();
      await pending;
    },
  );
  await page.goto(`/companies/${listingId}?market=US`);
  const chart = page.getByRole("region", { name: "Price history" });
  try {
    await chart.getByText("Indicators", { exact: true }).click();
    await chart.getByLabel("Price overlay").selectOption("sma");
    await requesting;
    rights = "derive-denied";
    await chart.getByRole("button", { name: "Refresh history" }).click();
    await expect(chart.getByText("50.50000001 USD").first()).toBeVisible();
    release();
    await chart
      .getByText(/Indicators/)
      .first()
      .click();
    await expect(
      chart.getByText("Indicator calculation permission is unavailable."),
    ).toBeVisible();
    await expect(chart.getByText("SMA 20 · 49.7500 USD")).toHaveCount(0);
  } finally {
    release();
  }
});

test("Single observation and a grouped event on a missing date stay explicit", async ({
  page,
}) => {
  await mockCompany(page, "IN");
  await mockChart(page, "IN", () => "allowed", true);
  await page.goto(`/companies/${listingId}?market=IN`);
  const chart = page.getByRole("region", { name: "Price history" });
  await expect(chart.locator("canvas").first()).toBeVisible();
  await chart.getByText("Indicators", { exact: true }).click();
  await chart.getByLabel("Price overlay").selectOption("sma");
  await expect(
    chart.getByText(/SMA 20 · Insufficient compatible history/),
  ).toBeVisible();
  await chart.getByText(/Corporate actions/).click();
  await chart
    .getByRole("button", { name: /24 Jun 2024 · Split \/ Dividend/ })
    .click();
  await expect(chart.getByText("24 Jun 2024 · Missing session")).toBeVisible();
  await expect(
    chart.getByText("No price observation for this date."),
  ).toBeVisible();
  const detail = chart.getByRole("region", { name: "Events on 24 Jun 2024" });
  await expect(detail.getByText("Split factor 2:1")).toBeVisible();
  await expect(detail.getByText("Cash dividend 0.5 INR")).toBeVisible();
});

test("Chart refresh drops revoked indicator and storage payloads, and preserves prices on study errors", async ({
  page,
}) => {
  let mode: "allowed" | "derive-denied" | "storage-denied" | "study-error" =
    "allowed";
  await mockCompany(page, "US");
  await mockChart(page, "US", () => mode);
  await page.goto(`/companies/${listingId}?market=US`);
  const chart = page.getByRole("region", { name: "Price history" });
  await expect(chart.locator("canvas").first()).toBeVisible();
  await chart.getByText("Indicators", { exact: true }).click();
  mode = "study-error";
  await chart.getByLabel("Price overlay").selectOption("sma");
  await expect(chart.getByText("Indicators unavailable.")).toBeVisible();
  await expect(chart.getByText("50.50000001 USD").first()).toBeVisible();
  mode = "allowed";
  await chart.getByRole("button", { name: "Retry indicators" }).click();
  await expect(chart.getByText("SMA 20 · 49.7500 USD")).toBeVisible();
  mode = "derive-denied";
  await chart.getByRole("button", { name: "Refresh history" }).click();
  await expect(chart.getByText("50.50000001 USD").first()).toBeVisible();
  await expect(chart.getByText("SMA 20 · 49.7500 USD")).toHaveCount(0);
  mode = "storage-denied";
  await chart.getByRole("button", { name: "Refresh history" }).click();
  await expect(chart.getByText("Price history unavailable.")).toBeVisible();
  await expect(chart.locator("canvas")).toHaveCount(0);
});

test("India company Home navigation preserves market and quote fallback names its basis", async ({
  page,
}) => {
  await mockCompany(page, "IN");
  await page.route(`**/api/v1/instruments/${listingId}/quote?*`, (route) =>
    route.fulfill({
      json: {
        ...demo,
        instrument_id: listingId,
        adjustment: "raw",
        currency: "INR",
        availability: "available",
        freshness: "stale",
        price: "101",
        as_of: "2024-07-03T10:00:00Z",
        source: { source_ref: sourceRef, feed_scope: "synthetic" },
      },
    }),
  );
  await page.goto(`/companies/${listingId}?market=IN`);
  const chart = page.getByRole("region", { name: "Price history" });
  await expect(
    chart.getByText("Separate unadjusted historical quote"),
  ).toBeVisible();
  await expect(chart.getByText("Price history unavailable.")).toBeVisible();
  await page
    .getByRole("navigation", { name: "Primary" })
    .getByRole("link", { name: "Home" })
    .click();
  await expect(page).toHaveURL(/\?market=IN$/);
  await expect(
    page.getByRole("main").getByRole("radio", { name: "India" }),
  ).toBeChecked();
});

test("Chart rejects an invalid observation response, then retries safely", async ({
  page,
}) => {
  await mockCompany(page, "IN");
  await mockChart(page, "IN");
  await page.route(
    `**/api/v1/instruments/${listingId}/chart?*`,
    (route) =>
      route.fulfill({
        json: { ...demo, market: "US", instrument_id: issuerId, points: [] },
      }),
    { times: 1 },
  );
  await page.goto(`/companies/${listingId}?market=IN`);
  const chart = page.getByRole("region", { name: "Price history" });
  await expect(chart.getByText("Couldn’t load price history.")).toBeVisible();
  await expect(chart.locator("canvas")).toHaveCount(0);
  await chart.getByRole("button", { name: "Retry history" }).press("Enter");
  await expect(
    chart.getByText(/Synthetic historical data · Split-adjusted · XNSE/),
  ).toBeVisible();
  await expect(chart.locator("canvas").first()).toBeVisible();
});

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
    await mockChart(page, "IN");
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

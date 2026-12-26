import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const resultPanel = (page: Page) =>
  page.getByRole("region", { name: "Calculation result" });

async function fill(page: Page, fields: Record<string, string>) {
  for (const [label, value] of Object.entries(fields)) {
    await page.getByLabel(label, { exact: true }).fill(value);
  }
}

test("calculates from real API responses and preserves a previous result through edits and retry", async ({
  page,
}) => {
  await page.goto("/explore?market=IN");
  await page.getByRole("link", { name: "Calculators", exact: true }).click();
  await expect(page).toHaveURL(/\/explore\/calculators\?market=IN$/);
  await expect(page.getByRole("radio", { name: "INR (₹)" })).toBeChecked();
  const calculate = page.getByRole("button", {
    name: "Calculate",
    exact: true,
  });
  const result = resultPanel(page);
  await expect(result).toContainText("Enter values");
  await calculate.click();
  const principal = page.getByLabel("Starting amount (INR)", { exact: true });
  await expect(principal).toBeFocused();
  await expect(principal).toHaveAttribute("aria-invalid", "true");
  await fill(page, {
    "Starting amount (INR)": "1,00,000",
    "Nominal annual rate (%)": "5",
    "Term (years)": "2",
  });
  await page.getByRole("radio", { name: "Annual", exact: true }).press("Space");
  await calculate.click();
  await expect(result).toContainText("₹1,10,250.00");
  await expect(result).toContainText("₹10,250.00");
  await principal.fill("1,000");
  await expect(result).toContainText("Inputs changed");
  await expect(result).toContainText("₹1,10,250.00");
  await page.route(
    "**/api/v1/calculators/compound",
    (route) => route.fulfill({ status: 503, json: {} }),
    { times: 1 },
  );
  await calculate.click();
  await expect(result).toContainText("Your entries are still here.");
  await expect(principal).toHaveValue("1,000");
  await result.getByRole("button", { name: "Retry" }).click();
  await expect(result).toContainText("₹1,102.50");
  await expect(result).not.toContainText("Inputs changed");

  const compound = page.getByRole("tab", { name: "Compound interest" });
  await compound.press("ArrowRight");
  const cagr = page.getByRole("tab", { name: "CAGR" });
  await expect(cagr).toBeFocused();
  await expect(cagr).toHaveAttribute("aria-selected", "true");
  await page.getByRole("radio", { name: "USD ($)" }).press("Space");
  await fill(page, {
    "Starting value (USD)": "100",
    "Ending value (USD)": "81",
    "Term (years)": "2",
  });
  await calculate.click();
  await expect(result).toContainText("-10.00%");
  await expect(result).toContainText("Loss");

  await page.getByRole("tab", { name: "SIP", exact: true }).click();
  await fill(page, {
    "Monthly contribution (USD)": "100",
    "Expected nominal annual return (%)": "6",
    "Term (months)": "12",
  });
  await calculate.click();
  await expect(result).toContainText("$1,233.56");
  await expect(result).toContainText("$1,200.00");

  await page.getByRole("tab", { name: "Investment return" }).click();
  await fill(page, {
    "Initial cost (USD)": "5,000",
    "Ending value (USD)": "4,200",
    "Cash income or dividends (USD) · optional": "150",
    "Fees (USD) · optional": "50",
  });
  await calculate.click();
  await expect(result).toContainText("$700.00");
  await expect(result).toContainText("-14.00%");
  await expect(result).toContainText("Loss");
});

test("the populated calculator reflows and passes axe in both palettes", async ({
  page,
}, testInfo) => {
  test.setTimeout(60_000);
  await page.goto("/explore/calculators");
  await fill(page, {
    "Starting amount (USD)": "10,000.00",
    "Nominal annual rate (%)": "8.00",
    "Term (years)": "5",
  });
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  await expect(resultPanel(page)).toContainText("$14,898.46");
  for (const [width, colorScheme] of [
    [320, "light"],
    [390, "light"],
    [390, "dark"],
    [768, "dark"],
    [1440, "light"],
    [1440, "dark"],
  ] as const) {
    await page.setViewportSize({ width, height: 920 });
    await page.emulateMedia({ colorScheme });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(violations, `${width}px ${colorScheme}`).toEqual([]);
    await page.screenshot({
      path: testInfo.outputPath(`calculator-${width}-${colorScheme}.png`),
      fullPage: true,
    });
  }
});

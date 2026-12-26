import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("synthetic attachments validate scope, wait for Send and revoke evidence on deletion", async ({
  page,
}, testInfo) => {
  test.skip(
    process.env.FINFETCH_ATTACHMENT_FIXTURES !== "true",
    "Requires isolated attachment fixture mode.",
  );
  test.setTimeout(90_000);
  await page.goto("/account/sign-in");
  await page
    .getByRole("button", { name: "Continue with Google (local test)" })
    .click();
  await page
    .getByLabel("Google test email")
    .fill(`${randomUUID()}@example.test`);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Skip to Home" }).click();
  await expect(page).toHaveURL("/");
  await page.goto("/ai");
  const question = page.getByRole("textbox", {
    name: "Ask a financial question",
  });
  await expect(
    page.getByRole("button", { name: "Attach", exact: true }),
  ).toBeEnabled();
  await question.fill("Calculate the selected synthetic amounts.");
  const input = page.locator('input[type="file"]');
  await input.setInputFiles({
    name: "sample.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("invalid PDF"),
  });
  const draft = page.getByRole("list", { name: "Draft attachments" });
  await expect(draft.getByRole("alert")).toContainText("Invalid PDF signature");
  await expect(question).toHaveValue(
    "Calculate the selected synthetic amounts.",
  );
  await expect(
    page.getByRole("button", { name: "Send", exact: true }),
  ).toBeDisabled();
  await draft.getByRole("button", { name: "Remove sample.pdf" }).click();
  await input.setInputFiles({
    name: "sample revenue.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("Quarter,Amount\nQ1,12.10\nQ2,0.20\n"),
  });
  await expect(draft.getByRole("status")).toContainText("Ready");
  await expect(page.getByRole("article", { name: "Your message" })).toHaveCount(
    0,
  );
  await draft
    .getByRole("button", { name: "Details for sample revenue.csv" })
    .click();
  const dialog = page.getByRole("dialog", { name: "File details" });
  await dialog.getByLabel("Cell range").fill("B2:B3");
  await dialog.getByRole("button", { name: "Save scope" }).click();
  await expect(draft).toContainText("B2:B3");
  await expect(
    draft.getByRole("button", { name: "Details for sample revenue.csv" }),
  ).toBeFocused();
  for (const [width, theme] of [
    [320, "light"],
    [390, "dark"],
    [768, "light"],
    [1440, "dark"],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: theme });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    const result = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(result.violations).toEqual([]);
    if (width === 390 || width === 1440)
      await page.screenshot({
        path: testInfo.outputPath(`attachments-${width}.png`),
        fullPage: true,
      });
  }
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const response = page.getByRole("article", { name: "FinFetch AI response" });
  await expect(response).toContainText("sum 12.30 (2 numeric cells)");
  await expect(
    page.getByRole("article", { name: "Your message" }),
  ).toContainText("B2:B3");
  await page
    .getByRole("button", { name: "Save to Library sample revenue.csv" })
    .click();
  await page
    .getByRole("dialog", { name: "Save to Library?" })
    .getByRole("button", { name: "Save to Library", exact: true })
    .click();
  await expect(
    page.getByRole("article", { name: "Your message" }),
  ).toContainText("Saved to Library");
  await page.getByRole("button", { name: "Delete sample revenue.csv" }).click();
  await page
    .getByRole("dialog", { name: "Delete file?" })
    .getByRole("button", { name: "Delete file", exact: true })
    .click();
  await expect(response).toContainText("File expired, deleted or unavailable.");
  await expect(response).not.toContainText("12.30");
  await expect(
    page.getByRole("article", { name: "Your message" }),
  ).toContainText("File expired or deleted");
});

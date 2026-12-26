import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("Library files are reusable, downloadable and deletion removes dependent evidence", async ({
  page,
}, testInfo) => {
  test.skip(
    process.env.FINFETCH_ATTACHMENT_FIXTURES !== "true",
    "Requires isolated synthetic attachment fixtures.",
  );
  test.setTimeout(90000);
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
  await page.goto("/library");
  await page.getByRole("button", { name: "Files (0)", exact: true }).click();
  await page.getByRole("button", { name: "Upload file" }).click();
  let dialog = page.getByRole("dialog", { name: "Upload to Library" });
  await dialog.locator("input[type=file]").setInputFiles({
    name: "Revenue sample.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("Quarter,Amount\nQ1,12.10\nQ2,0.20\n"),
  });
  await dialog.getByRole("button", { name: "Save to Library" }).click();
  const rows = page.getByRole("list", { name: "Saved research" });
  await expect(
    rows.getByRole("heading", { name: "Revenue sample.csv" }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Storage usage" }),
  ).toContainText("1 of 100 files");
  await rows
    .getByRole("button", { name: "Preview Revenue sample.csv" })
    .click();
  dialog = page.getByRole("dialog", { name: "File preview" });
  await dialog.getByRole("button", { name: "Load preview" }).click();
  await expect(
    dialog.getByRole("region", { name: "Bounded preview" }),
  ).toContainText("12.3");
  const downloaded = page.waitForEvent("download");
  await dialog.getByRole("button", { name: "Download original" }).click();
  expect((await downloaded).suggestedFilename()).toBe("Revenue sample.csv");
  await dialog.getByRole("button", { name: "Close" }).click();
  for (const [width, theme] of [
    [1440, "light"],
    [1440, "dark"],
    [768, "light"],
    [390, "light"],
    [390, "dark"],
    [320, "light"],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: theme });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    expect(
      (
        await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          .analyze()
      ).violations,
    ).toEqual([]);
    await page.screenshot({
      path: testInfo.outputPath(`files-${width}-${theme}.png`),
      fullPage: true,
    });
  }
  await rows
    .getByRole("button", { name: "Attach to chat Revenue sample.csv" })
    .click();
  dialog = page.getByRole("dialog", { name: "Attach to chat" });
  await dialog.getByRole("button", { name: "Continue to chat" }).click();
  await expect(page).toHaveURL("/ai");
  await page.getByRole("button", { name: "Attach selected file" }).click();
  const drafts = page.getByRole("list", { name: "Draft attachments" });
  await expect(drafts).toContainText("Revenue sample.csv");
  await drafts
    .getByRole("button", { name: "Remove Revenue sample.csv" })
    .click();
  await expect(drafts).toHaveCount(0);
  await page.getByRole("button", { name: "Choose from Library" }).click();
  dialog = page.getByRole("dialog", { name: "Choose from Library" });
  await dialog.getByRole("checkbox", { name: /Revenue sample.csv/ }).check();
  await dialog.getByRole("button", { name: "Attach selected" }).click();
  await expect(drafts).toContainText("Revenue sample.csv");
  await expect(page.getByRole("article", { name: "Your message" })).toHaveCount(
    0,
  );
  await page
    .getByRole("textbox", { name: "Ask a financial question" })
    .fill("Calculate synthetic amounts.");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const response = page.getByRole("article", { name: "FinFetch AI response" });
  await expect(response).toContainText("sum 12.30 (2 numeric cells)");
  await response.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    response.getByRole("button", { name: "Unsave", exact: true }),
  ).toBeVisible();
  await page.goto("/library");
  await page.getByRole("button", { name: "Files (1)", exact: true }).click();
  await rows
    .getByRole("button", { name: "Actions for Revenue sample.csv" })
    .click();
  dialog = page.getByRole("dialog", { name: "File actions" });
  await dialog.getByRole("button", { name: "Delete file" }).click();
  await expect(dialog).toContainText(
    "1 affected conversations · 1 saved AI responses",
  );
  await dialog.getByRole("button", { name: "Delete file" }).click();
  await expect(
    page.getByRole("region", { name: "Storage usage" }),
  ).toContainText("0 of 100 files");
  await page
    .getByRole("button", { name: "AI responses (1)", exact: true })
    .click();
  await expect(rows).toContainText("Unavailable saved item");
});

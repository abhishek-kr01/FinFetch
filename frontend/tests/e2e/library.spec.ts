import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function signIn(page: Page) {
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
}

async function accessibility(page: Page) {
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
}

test("Library notes and saved AI responses remain private, searchable and reusable", async ({
  page,
}, testInfo) => {
  test.setTimeout(90_000);
  await signIn(page);
  await page.goto("/library");
  await expect(
    page.getByText("Save screeners, reports, news", { exact: false }),
  ).toBeVisible();
  const newNote = page.getByRole("button", { name: "New note" });
  await newNote.click();
  let dialog = page.getByRole("dialog", { name: "New research note" });
  await accessibility(page);
  await dialog.getByLabel("Title").fill("Quarterly thesis");
  await dialog
    .getByLabel("Note content")
    .fill("Margin research <script>plain text</script>");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  const notes = page.getByRole("list", { name: "Saved research" });
  await expect(
    notes.getByRole("heading", { name: "Quarterly thesis" }),
  ).toBeVisible();
  const search = page.getByRole("searchbox", { name: "Search saved research" });
  await search.fill("Margin research");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(
    notes.getByRole("heading", { name: "Quarterly thesis" }),
  ).toBeVisible();
  await notes.getByRole("button", { name: "Edit Quarterly thesis" }).click();
  dialog = page.getByRole("dialog", { name: "Edit research note" });
  await expect(dialog.getByLabel("Note content")).toHaveValue(
    "Margin research <script>plain text</script>",
  );
  await dialog.getByLabel("Title").fill("Revised thesis");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    notes.getByRole("heading", { name: "Revised thesis" }),
  ).toBeVisible();
  await search.fill("");
  await page.goto("/ai");
  await page
    .getByRole("textbox", { name: "Ask a financial question" })
    .fill("What is compound interest?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const answer = page.getByRole("article", { name: "FinFetch AI response" });
  await expect(
    answer.getByRole("button", { name: "Save", exact: true }),
  ).toBeEnabled();
  await answer.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    answer.getByRole("button", { name: "Unsave", exact: true }),
  ).toBeVisible();
  await page.goto("/library");
  await expect(page.getByText("Showing 3 of 3 items")).toBeVisible();
  await page.getByRole("button", { name: "AI responses (1)" }).click();
  const response = notes.getByRole("article");
  await response.getByRole("button", { name: /^Actions for/ }).click();
  dialog = page.getByRole("dialog", { name: "Saved item actions" });
  await dialog.getByRole("button", { name: "Rename", exact: true }).click();
  await dialog
    .getByRole("textbox", { name: "Title" })
    .fill("Compound interest answer");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    response.getByRole("heading", { name: "Compound interest answer" }),
  ).toBeVisible();
  await response
    .getByRole("button", { name: "Open in chat Compound interest answer" })
    .click();
  await expect(page).toHaveURL(/\/ai\?conversation=.*&response=/);
  await expect(
    page.getByText(
      "Viewing a saved response in its original conversation branch.",
    ),
  ).toBeVisible();
  await expect(answer).toContainText(/compound interest/i);
  await page
    .getByRole("button", { name: "Resume latest conversation" })
    .click();
  await expect(
    page.getByRole("textbox", { name: "Ask a financial question" }),
  ).toBeVisible();
  await page.goto("/library");
  await expect(page.getByText("Showing 3 of 3 items")).toBeVisible();
  for (const [width, theme] of [
    [1440, "light"],
    [1440, "dark"],
    [768, "light"],
    [390, "light"],
    [390, "dark"],
    [320, "light"],
  ] as const) {
    await page.setViewportSize({ width, height: 884 });
    await page.emulateMedia({ colorScheme: theme });
    await accessibility(page);
    await page.screenshot({
      path: testInfo.outputPath(`library-${width}-${theme}.png`),
      fullPage: true,
    });
  }
  await page
    .getByRole("button", { name: "Actions for Compound interest answer" })
    .click();
  dialog = page.getByRole("dialog", { name: "Saved item actions" });
  await dialog.getByRole("button", { name: "Remove saved response" }).click();
  await expect(
    dialog.getByRole("heading", { name: "Remove saved response?" }),
  ).toBeFocused();
  await accessibility(page);
  await expect(dialog).toContainText(
    "The original message remains in its conversation.",
  );
  await dialog.getByRole("button", { name: "Remove from Library" }).click();
  await expect(page.getByText("Showing 2 of 2 items")).toBeVisible();
  await page.getByRole("button", { name: "Notes (1)" }).click();
  await page
    .getByRole("button", { name: "Actions for Revised thesis" })
    .click();
  await dialog.getByRole("button", { name: "Delete note" }).click();
  await dialog.getByRole("button", { name: "Delete permanently" }).click();
  await expect(page.getByText("No saved notes yet.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Chats (1)" })).toBeVisible();
});

test("Library reopens exact saved research and shows authorized report metadata", async ({
  page,
}) => {
  test.skip(
    process.env.FINFETCH_RESEARCH_FIXTURES !== "true",
    "Requires seeded synthetic US and India research",
  );
  test.setTimeout(60_000);
  await signIn(page);
  await page.goto("/news?market=US&section=reports");
  const reports = page.getByRole("list", { name: "Report results" });
  await expect(reports.getByRole("article").first()).toBeVisible();
  const report = reports.getByRole("article").first();
  const title = await report.getByRole("heading").textContent();
  await report.getByRole("button", { name: "Save to Library" }).click();
  await expect(
    report.getByRole("button", { name: "Saved", exact: true }),
  ).toBeVisible();
  await page.goto("/library");
  const rows = page.getByRole("list", { name: "Saved research" });
  await expect(rows.getByRole("heading", { name: title! })).toBeVisible();
  await rows.getByRole("button", { name: `View details ${title}` }).click();
  const dialog = page.getByRole("dialog", { name: "Saved source" });
  await expect(dialog).toContainText("Period ended");
  await expect(dialog).toContainText("Synthetic example");
  await dialog.getByRole("button", { name: "Close", exact: true }).click();
  await page.goto("/explore/screener?market=IN");
  const save = page.getByRole("button", { name: "Save screen", exact: true });
  await save.click();
  const saveDialog = page.getByRole("dialog", { name: "Save screen" });
  await saveDialog
    .getByRole("textbox", { name: "Screen name" })
    .fill("India screen");
  await saveDialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(saveDialog).toContainText("Screen saved.");
  await page.goto("/library");
  await rows.getByRole("button", { name: "Open India screen" }).click();
  await expect(page).toHaveURL(/\/explore\/screener\?market=IN/);

  const listings = [];
  for (const market of ["US", "IN"]) {
    const catalog = await page.request.get(
      `/api/v1/instruments?market=${market}&limit=2`,
    );
    expect(catalog.ok()).toBe(true);
    const catalogPage = await catalog.json();
    listings.push({
      market,
      instrument_id: catalogPage.items[0].instrument_id,
    });
  }
  const auth = await page.request.get("/api/v1/auth/context");
  const { csrf } = await auth.json();
  const savedComparison = await page.request.post(
    "/api/v1/research/saved-comparisons",
    {
      headers: { Origin: new URL(page.url()).origin, "X-FinFetch-CSRF": csrf },
      data: {
        title: "Selected revenue peers",
        spec: {
          listings,
          period: "annual",
          metrics: ["revenue"],
          performance: false,
        },
      },
    },
  );
  expect(savedComparison.status()).toBe(201);
  await page.goto("/library");
  await rows
    .getByRole("button", { name: "Open Selected revenue peers" })
    .click();
  await expect(page).toHaveURL(/\/compare\?.*metrics=revenue/);
});

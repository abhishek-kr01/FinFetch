import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function accessibility(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(result.violations).toEqual([]);
}

test("Ask AI hands off hypothetical inputs privately and waits for explicit Send", async ({
  page,
}, testInfo) => {
  test.setTimeout(60_000);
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
  await page.setViewportSize({ width: 390, height: 884 });
  await page.goto("/explore/calculators?market=IN");
  await page.getByRole("tab", { name: "CAGR" }).click();
  await page.getByLabel("Starting value (INR)", { exact: true }).fill("100");
  await page.getByLabel("Ending value (INR)", { exact: true }).fill("125");
  await page.getByLabel("Term (years)", { exact: true }).fill("1");
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "Calculation result" }),
  ).toContainText("25.00%");
  const writes: string[] = [];
  page.on("request", (request) => {
    if (
      request.method() === "POST" &&
      request.url().includes("/api/v1/conversations")
    )
      writes.push(request.url());
  });
  await page.getByRole("button", { name: "Ask AI", exact: true }).click();
  await expect(page).toHaveURL(/\/ai$/);
  const context = page.getByRole("region", {
    name: "Attached research context",
  });
  await expect(
    context.getByText("Hypothetical", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Ask a financial question" }),
  ).toHaveValue("Explain this hypothetical calculation and its assumptions.");
  expect(writes).toHaveLength(0);
  await accessibility(page);
  await page.screenshot({
    path: testInfo.outputPath("ask-ai-phone.png"),
    fullPage: true,
  });
  await context.getByRole("button", { name: "Inspect" }).click();
  await expect(
    page.getByRole("dialog", { name: "Research context" }),
  ).toContainText("INR");
  await page.keyboard.press("Escape");
  await expect(context.getByRole("button", { name: "Inspect" })).toBeFocused();
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(
    page.getByRole("article", { name: "FinFetch AI response" }),
  ).toContainText("Annualized growth: 25%");
  expect(writes).toHaveLength(2);
  const answer = page.getByRole("article", { name: "FinFetch AI response" });
  await expect(
    answer.getByRole("region", { name: "Structured evidence" }),
  ).toContainText("25 %");
  await answer.getByRole("button", { name: "Inspect source 1" }).click();
  await expect(page.getByRole("dialog", { name: "Source 1" })).toContainText(
    "FinFetch calculator",
  );
  await page.keyboard.press("Escape");
  await expect(
    answer.getByRole("button", { name: "Inspect source 1" }),
  ).toBeFocused();
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await answer.getByRole("button", { name: "Copy", exact: true }).click();
  await expect(answer.getByRole("status")).toContainText(
    "Copied to clipboard.",
  );
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(
    "Annualized growth: 25%",
  );
  await answer.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    answer.getByRole("button", { name: "Unsave", exact: true }),
  ).toBeVisible();
  const download = page.waitForEvent("download");
  await answer.getByRole("button", { name: "Export", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("finfetch-response.txt");
  await answer.getByRole("button", { name: "Unsave", exact: true }).click();
  await expect(
    answer.getByRole("button", { name: "Save", exact: true }),
  ).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ colorScheme: "dark" });
  await accessibility(page);
  await page.screenshot({
    path: testInfo.outputPath("ask-ai-desktop.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Remove research context" }).click();
  await expect(
    page.getByRole("button", { name: "Remove research context" }),
  ).toHaveCount(0);

  // Exercised additionally when the disposable PostgreSQL fixture catalog and
  // M6B AI processing grants have been provisioned.
  if (process.env.FINFETCH_RESEARCH_FIXTURES === "true") {
    const catalog = await page.request.get(
      "/api/v1/instruments?market=US&q=Maple",
    );
    expect(catalog.ok()).toBeTruthy();
    const { items } = (await catalog.json()) as {
      items: { instrument_id: string }[];
    };
    expect(items).toHaveLength(1);
    const [listing] = items;
    if (!listing)
      throw new Error("The US synthetic listing fixture is missing.");
    await page.goto(
      `/companies/${listing.instrument_id}?market=US&view=analysis`,
    );
    await page.getByRole("button", { name: "Ask AI", exact: true }).click();
    await expect(page).toHaveURL(/\/ai$/);
    await expect(
      page.getByRole("region", { name: "Attached research context" }),
    ).toContainText("Synthetic Maple Grid");
    expect(writes).toHaveLength(2);
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(
      page.getByRole("article", { name: "FinFetch AI response" }),
    ).toContainText("Synthetic net margin:");
    const researchAnswer = page.getByRole("article", {
      name: "FinFetch AI response",
    });
    await expect(
      researchAnswer.getByRole("region", { name: "Structured evidence" }),
    ).toBeVisible();
    await researchAnswer
      .getByRole("button", { name: "Show the annual income statement." })
      .click();
    await expect(
      page.getByRole("textbox", { name: "Ask a financial question" }),
    ).toHaveValue("Show the annual income statement.");
    await page
      .getByRole("textbox", { name: "Ask a financial question" })
      .fill("Show US companies with net margin of at least 10%");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    const review = page.getByRole("form", { name: "Review screener filters" });
    await expect(review.getByLabel("Threshold (%)")).toHaveValue("10");
    await expect(page).toHaveURL(/\/ai$/);
    await page.setViewportSize({ width: 320, height: 900 });
    await accessibility(page);
    await review.getByLabel("Threshold (%)").fill("12.5");
    await review.getByRole("button", { name: "Apply filters" }).click();
    await expect(page).toHaveURL(/\/explore\/screener\?market=US/);
    await expect(page.getByRole("heading", { name: "Screener" })).toBeVisible();
    const auth = await page.request.get("/api/v1/auth/context");
    const csrf = (await auth.json()).csrf as string;
    const headers = {
      Origin: "http://127.0.0.1:3100",
      "X-FinFetch-CSRF": csrf,
    };
    const created = await page.request.post("/api/v1/conversations", {
      headers,
    });
    expect(created.status()).toBe(201);
    const cid = (await created.json()).id as string;
    const submitted = await page.request.post(
      `/api/v1/conversations/${cid}/messages`,
      {
        headers: { ...headers, "Idempotency-Key": randomUUID() },
        data: {
          content: "Show historical prices.",
          research_context: {
            kind: "chart",
            market: "US",
            instrument_id: listing.instrument_id,
            start: "2024-06-17",
            through: "2024-06-21",
            adjustment: "split_adjusted",
          },
        },
      },
    );
    expect(submitted.status()).toBe(202);
    await page.goto("/ai");
    await expect(
      page.getByRole("region", { name: "Structured evidence" }),
    ).toBeVisible();
    const chart = page.getByText("View accessible chart data", { exact: true });
    await expect(chart).toBeVisible();
    await chart.click();
    await expect(
      page.getByRole("region", {
        name: "Synthetic historical daily closes values",
      }),
    ).toContainText("USD");
    await accessibility(page);
    await page.screenshot({
      path: testInfo.outputPath("structured-chart-phone.png"),
      fullPage: true,
    });
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "light" });
    await accessibility(page);
    await page.screenshot({
      path: testInfo.outputPath("structured-chart-desktop.png"),
      fullPage: true,
    });
  }
});

test("AI conversations use the real local fixture API and accessible responsive workspace", async ({
  page,
}, testInfo) => {
  test.setTimeout(120_000);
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
  const main = page.getByRole("main");
  const composer = main.getByRole("textbox", {
    name: "Ask a financial question",
  });
  await expect(main.getByText("Educational & synthetic preview")).toBeVisible();
  await expect(
    main.getByText("What would you like to research?"),
  ).toBeVisible();
  await expect(
    main.getByRole("button", { name: "Attach (off)" }),
  ).toBeDisabled();
  await expect(
    main.getByRole("button", { name: "Web search (off)" }),
  ).toBeDisabled();
  for (const [width, colorScheme] of [
    [320, "light"],
    [390, "dark"],
    [768, "dark"],
    [1440, "light"],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    await accessibility(page);
    if (width !== 768)
      await page.screenshot({
        path: testInfo.outputPath(`empty-${width}-${colorScheme}.png`),
        fullPage: true,
      });
  }
  await main
    .getByRole("button", { name: /What does the P\/E ratio measure/ })
    .click();
  await expect(composer).toBeFocused();
  await main.getByLabel("Example context").selectOption("US");
  await main
    .getByRole("button", { name: /SYNTH · Synthetic Maple Grid/ })
    .click();
  const context = page.getByRole("dialog", { name: "Example company context" });
  await expect(context.getByText(/XNAS · USD/)).toBeVisible();
  await accessibility(page);
  await page.keyboard.press("Escape");
  await main.getByRole("button", { name: "Remove context" }).click();
  await main.getByLabel("Example context").selectOption("IN");
  await main.getByRole("button", { name: "Send" }).click();
  const ai = main.getByRole("article", { name: "FinFetch AI response" });
  await expect(ai.getByText(/Synthetic Monsoon Textiles/)).toBeVisible();
  await expect(ai.getByRole("button", { name: "Regenerate" })).toBeEnabled();
  await expect(ai.getByText(/20x/)).toBeVisible();
  await main.getByRole("button", { name: "Rename", exact: true }).click();
  const rename = page.getByRole("dialog", { name: "Rename conversation" });
  await rename.getByLabel("Conversation title").fill("My AI research");
  await rename.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    main.getByRole("heading", { name: "My AI research" }),
  ).toBeVisible();
  await main.getByRole("button", { name: "Edit & resubmit" }).click();
  await main
    .getByLabel("Editing user message")
    .fill("Explain revenue and profit");
  await main.getByRole("button", { name: "Save & resubmit" }).click();
  await expect(ai.getByText(/Revenue is the income/)).toBeVisible();
  await expect(ai.getByRole("button", { name: "Regenerate" })).toBeEnabled();
  await ai.getByRole("button", { name: "Regenerate" }).click();
  await expect(ai.getByText(/Revenue is the income/)).toBeVisible();
  await expect(ai.getByRole("button", { name: "Regenerate" })).toBeEnabled();
  // Force a transport interruption before the fourth run is claimed. It remains
  // owned and queued, and the actual cancel API must end it without generating.
  await page.route("**/api/v1/ai/runs/*/stream", (route) => route.abort());
  await composer.fill("What is compound interest?");
  await main.getByRole("button", { name: "Send" }).click();
  await expect(main.getByText(/Connection interrupted/)).toBeVisible();
  await main.getByRole("button", { name: "Stop generation" }).click();
  await expect(
    main.getByText("Generation stopped. Your question is preserved."),
  ).toBeVisible();
  await expect(main.getByText(/Connection interrupted/)).toHaveCount(0);
  await page.unroute("**/api/v1/ai/runs/*/stream");
  await page.reload();
  await main.getByRole("button", { name: /My AI research/ }).click();
  await expect(ai.filter({ hasText: /Revenue is the income/ })).toBeVisible();
  await expect(ai.filter({ hasText: /Generation stopped/ })).toBeVisible();
  for (const [width, colorScheme] of [
    [320, "dark"],
    [390, "light"],
    [768, "light"],
    [1440, "dark"],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    await accessibility(page);
    if (width !== 768)
      await page.screenshot({
        path: testInfo.outputPath(`active-${width}-${colorScheme}.png`),
        fullPage: true,
      });
    if (width < 1024) {
      const trigger = main.getByRole("button", {
        name: "History",
        exact: true,
      });
      await trigger.focus();
      await page.keyboard.press("Enter");
      const drawer = page.getByRole("dialog", { name: "Conversation history" });
      await expect(
        drawer.getByRole("button", { name: /My AI research/ }),
      ).toBeVisible();
      await accessibility(page);
      await page.keyboard.press("Escape");
      await expect(trigger).toBeFocused();
    }
  }
  await main.getByRole("button", { name: "Hide history" }).click();
  await expect(
    main.getByRole("button", { name: "Show history" }),
  ).toBeVisible();
  await main.getByRole("button", { name: "Delete", exact: true }).click();
  const deletion = page.getByRole("dialog", { name: "Delete conversation?" });
  await accessibility(page);
  await deletion.getByRole("button", { name: "Delete conversation" }).click();
  await expect(
    main.getByText("What would you like to research?"),
  ).toBeVisible();
  await main.getByRole("button", { name: "Show history" }).click();
  await expect(main.getByText(/No conversations yet/)).toBeVisible();
});

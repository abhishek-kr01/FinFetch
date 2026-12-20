import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function checkAccessibility(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(result.violations).toEqual([]);
}

for (const width of [1440, 768, 390, 320]) {
  test(`the ${width}px shell fits both palettes and exposes its navigation`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    const menu = page.getByRole("button", { name: "Menu", exact: true });

    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
      await expect(page.locator("html")).toHaveCSS("color-scheme", scheme);
      await expect(
        page.getByRole("button", { name: "Search companies in US" }),
      ).toBeVisible();
      await expect(
        page.getByRole("heading", { name: "Home", exact: true }),
      ).toBeVisible();
      await expect(page.getByRole("main").getByRole("status")).toContainText(
        "Market status and prices unavailable",
      );
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      await checkAccessibility(page);

      if (width === 1440 || width === 390) {
        await page.screenshot({
          path: testInfo.outputPath(`shell-${scheme}.png`),
        });
      }

      if (width < 1024) {
        await menu.click();
        await expect(page.getByRole("dialog", { name: "Menu" })).toBeVisible();
        await expect(page.getByRole("button", { name: "Close" })).toBeFocused();
        await checkAccessibility(page);
      }

      const nav = page.getByRole("navigation", { name: "Primary" });
      await expect(
        nav.getByRole("link", { name: "Home Current" }),
      ).toHaveAttribute("aria-current", "page");
      await expect(nav.getByRole("link")).toHaveCount(3);
      await expect(nav.getByRole("link", { name: "Explore" })).toBeVisible();
      await expect(nav.getByRole("link", { name: "News" })).toBeVisible();
      await expect(nav.getByText("Watchlists")).toHaveCount(0);
      await expect(page.getByRole("radio", { name: "System" })).toBeChecked();
      if (width < 1024) {
        await page.keyboard.press("Escape");
        await expect(menu).toBeFocused();
      }
    }
  });
}

test("explicit themes persist and System follows the device", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await page.getByRole("radio", { name: "System" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "Light" })).toBeChecked();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "Dark" })).toBeChecked();
  await expect(page.locator("html")).toHaveCSS(
    "background-color",
    "rgb(16, 24, 23)",
  );
  await page.reload();
  await expect(page.getByRole("radio", { name: "Dark" })).toBeChecked();
  await page.getByText("System", { exact: true }).click();
  await expect(page.locator("html")).toHaveCSS(
    "background-color",
    "rgb(247, 248, 247)",
  );
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveCSS(
    "background-color",
    "rgb(16, 24, 23)",
  );
});

test("a stored theme is applied before hydration", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.addInitScript(() =>
    localStorage.setItem("finfetch-theme", "dark"),
  );
  await page.route("**/_next/static/**/*.js", (route) => route.abort());
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("html")).toHaveCSS(
    "background-color",
    "rgb(16, 24, 23)",
  );
});

test("Search preserves input and restores focus without fabricating results", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 850 });
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to main content" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  const trigger = page.getByRole("button", {
    name: "Search companies in US",
  });
  await trigger.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Search companies" });
  const field = dialog.getByRole("searchbox", {
    name: "Company name or ticker",
  });
  await expect(field).toBeFocused();
  await field.fill("TEST");
  await expect(
    dialog.getByText("Company search is unavailable for this market."),
  ).toBeVisible();
  await checkAccessibility(page);
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(field).toHaveValue("TEST");
  await dialog.getByRole("button", { name: "Clear" }).click();
  await expect(field).toHaveValue("");
  await expect(field).toBeFocused();
  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(trigger).toBeFocused();
});

test("known private routes show denied and unknown routes return 404", async ({
  page,
}) => {
  for (const [path, label] of [
    ["/watchlists", "Watchlists"],
    ["/library", "Library"],
    ["/ai", "FinFetch AI"],
  ] as const) {
    await page.goto(path);
    const main = page.getByRole("main");
    await expect(
      main.getByRole("heading", { name: "Access denied" }),
    ).toBeVisible();
    await expect(main.getByText(`Sign in to open ${label}.`)).toBeVisible();
  }
  await page.getByRole("main").getByRole("link", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await checkAccessibility(page);
  const response = await page.goto("/unknown-page");
  expect(response?.status()).toBe(404);
  await expect(
    page.getByRole("heading", { name: "Page not found" }),
  ).toBeVisible();
  await checkAccessibility(page);
  await page.getByRole("link", { name: "Back to Home" }).click();
  await expect(page).toHaveURL("/");
});

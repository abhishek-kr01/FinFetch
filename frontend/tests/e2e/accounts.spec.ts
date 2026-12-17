import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";

const password = "a long local test phrase";
const replacement = "a different local phrase";

function address() {
  return `${randomUUID()}@example.test`;
}

async function access(page: Page, path: string) {
  await page.goto(path);
  await expect(
    page.getByText("Local test mode.", { exact: false }),
  ).toBeVisible();
}

async function checkAxe(page: Page) {
  const scan = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(scan.violations).toEqual([]);
}

async function signIn(page: Page, email: string, phrase = password) {
  await access(page, "/account/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(phrase);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

test("registration, explicit verification, recovery and fresh sign-in at phone width", async ({
  page,
}) => {
  const email = address();
  await page.setViewportSize({ width: 390, height: 860 });
  await page.emulateMedia({ colorScheme: "dark" });
  await access(page, "/account/create");
  await page.getByLabel("Full name").fill("Fixture Researcher");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await checkAxe(page);
  await page
    .getByRole("button", { name: "Create account", exact: true })
    .click();
  await page.getByRole("button", { name: "Open local test message" }).click();
  await expect(
    page.getByRole("button", { name: "Verify email", exact: true }),
  ).toBeEnabled();
  await expect(page).not.toHaveURL(/#token/);
  await page.getByRole("button", { name: "Verify email", exact: true }).click();
  await expect(
    page.getByText("Email verified. Sign in to continue."),
  ).toBeVisible();

  await page.getByRole("link", { name: "Forgot password?" }).click();
  await expect(page).toHaveURL(/\/account\/forgot(?:\?|$)/);
  await expect(
    page.getByRole("heading", { name: "Forgot your password?" }),
  ).toBeVisible();
  const resetEmail = page.getByLabel("Email");
  await resetEmail.fill(email);
  await expect(resetEmail).toHaveValue(email);
  await page.getByRole("button", { name: "Send reset instructions" }).click();
  await page.getByRole("button", { name: "Open local test message" }).click();
  await page.getByLabel("New password", { exact: true }).fill(replacement);
  await page.getByLabel("Confirm new password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Update password" }).click();
  await expect(page.getByText("The new passwords must match.")).toBeFocused();
  await page
    .getByLabel("Confirm new password", { exact: true })
    .fill(replacement);
  await page.getByRole("button", { name: "Update password" }).click();
  await expect(
    page.getByText("Password updated. Sign in again."),
  ).toBeVisible();

  await signIn(page, email, password);
  await expect(page.getByText("Email or password didn't match.")).toBeFocused();
  await page.getByLabel("Password", { exact: true }).fill(replacement);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("button", { name: "Skip to Home" }).click();
  await expect(page).toHaveURL("/");
});

test("Google fixture, settings, session controls and reauthenticated deletion", async ({
  page,
}) => {
  const email = address();
  await access(page, "/account/sign-in");
  await page
    .getByRole("button", { name: "Continue with Google (local test)" })
    .click();
  await page.getByLabel("Google test email").fill(email);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Skip to Home" }).click();
  await expect(page).toHaveURL("/");
  await page.getByRole("button", { name: /Account$/ }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(
    page.getByRole("heading", { name: "Settings", exact: true }),
  ).toBeVisible();
  await page.getByLabel("Display name").fill("Updated Researcher");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Preferences saved.")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Display name")).toHaveValue(
    "Updated Researcher",
  );
  await expect(page.getByText("No other active sessions.")).toBeVisible();
  for (const [width, scheme] of [
    [320, "dark"],
    [768, "light"],
    [1440, "light"],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: scheme });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    await checkAxe(page);
  }

  const trigger = page.getByRole("button", {
    name: "Sign out everywhere",
    exact: true,
  });
  await trigger.focus();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("dialog", { name: "Sign out everywhere?" }),
  ).toBeVisible();
  await checkAxe(page);
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();

  await page.getByRole("button", { name: "Delete account" }).click();
  await page.getByRole("button", { name: "Continue with Google test" }).click();
  await expect(page.getByLabel("Google test email")).toHaveValue(email);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page
    .getByRole("checkbox", { name: /confirm that I want to delete/ })
    .check();
  await page.getByRole("button", { name: "Confirm deletion" }).click();
  await expect(
    page.getByText("Account access has ended. Cleanup is pending."),
  ).toBeVisible();
  await page.goto("/settings");
  await expect(page.getByText("Sign in to open Settings")).toBeVisible();
});

for (const [width, palette] of [
  [320, "light"],
  [768, "dark"],
  [1440, "light"],
] as const) {
  test(`account controls reflow and remain accessible at ${width}px in ${palette}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: palette, reducedMotion: "reduce" });
    await access(page, "/account/sign-in");
    await expect(page.locator("html")).toHaveCSS("color-scheme", palette);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    const show = page.getByRole("button", { name: "Show password" });
    await show.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByLabel("Password", { exact: true })).toHaveAttribute(
      "type",
      "text",
    );
    await checkAxe(page);
  });
}

test("account pages enforce cache and frame policy, and sign-out clears another tab", async ({
  page,
  context,
}) => {
  const origin = new URL((await page.goto("/"))!.url()).origin;
  const startPage = await page.goto("/account/sign-in");
  expect(startPage?.headers()["cache-control"]).toContain("no-store");
  expect(startPage?.headers()["referrer-policy"]).toBe("no-referrer");
  expect(startPage?.headers()["content-security-policy"]).toContain(
    "frame-ancestors 'none'",
  );
  await page
    .getByRole("button", { name: "Continue with Google (local test)" })
    .click();
  await page.getByLabel("Google test email").fill(address());
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Skip to Home" }).click();
  await expect(page).toHaveURL("/");
  const other = await context.newPage();
  await other.goto(origin + "/settings");
  await expect(other.getByLabel("Display name")).toBeVisible();
  await expect(other.getByText("This device")).toBeVisible();
  await page.getByRole("button", { name: /Account$/ }).click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(other.getByText("Sign in to open Settings")).toBeVisible();
  await expect(other.getByLabel("Display name")).toHaveCount(0);
  await expect(other.getByText("This device")).toHaveCount(0);
});

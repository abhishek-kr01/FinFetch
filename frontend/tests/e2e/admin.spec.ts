import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";

const setup = `
import asyncio
import sys
from datetime import date, timedelta
from uuid import uuid4
from sqlalchemy import select
from finfetch.admin.access import enabled
from finfetch.admin.accounts import grant_local_role
from finfetch.db import Database, Job
from finfetch.identity.models import Account, PURGE_KIND
from finfetch.market.fixtures import dataset_id
from finfetch.market.ingestion import CatalogRequest, enqueue
from finfetch.settings import Settings

async def main():
    settings = Settings.load()
    if settings.app_env != "test" or not enabled(settings):
        raise SystemExit("Requires isolated admin fixtures")
    database = Database(settings.database)
    try:
        async with database.sessions.begin() as db:
            account = await db.scalar(select(Account.id).where(Account.email == sys.argv[1]))
            if not account:
                raise SystemExit("Fixture account missing")
            await grant_local_role(db, account, uuid4().hex, grant=True)
            db.add(Job(job_key=uuid4().hex, kind=PURGE_KIND, payload={},
                       state="failed", failure_code="attempts_exhausted", attempts=3))
            day = date(2001, 1, 1) + timedelta(days=uuid4().int % 7000)
            request = CatalogRequest(dataset_id=dataset_id("US"), market="US", start=day, through=day)
            if not await enqueue(db, settings, request):
                raise SystemExit("Could not seed a unique catalog job")
            job = await db.get(Job, request.job_key)
            job.state, job.failure_code, job.attempts = "failed", "provider_timeout", 5
    finally:
        await database.close()

asyncio.run(main())
`;

async function signIn(page: Page, email: string, destination = "/") {
  await page.goto("/account/sign-in?next=" + encodeURIComponent(destination));
  await page
    .getByRole("button", { name: "Continue with Google (local test)" })
    .click();
  await page.getByLabel("Google test email").fill(email);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
}

async function axe(page: Page) {
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
}

test("admin is unavailable by default", async ({ page }) => {
  test.skip(
    process.env.FINFETCH_ADMIN_FIXTURES === "true",
    "Verifies the default-off setting.",
  );
  const response = await page.goto("/admin");
  expect(response?.headers()["cache-control"]).toContain("no-store");
  await expect(page.getByText("Administration is unavailable.")).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Admin sections" }),
  ).toHaveCount(0);
  expect((await page.request.get("/api/v1/admin/accounts")).status()).toBe(404);
});

test("local admin verifies roles, audited actions and responsive accessibility", async ({
  page,
  browser,
  baseURL,
}, testInfo) => {
  test.skip(
    process.env.FINFETCH_ADMIN_FIXTURES !== "true",
    "Requires isolated admin fixtures.",
  );
  test.setTimeout(90_000);
  await page.goto("/admin");
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
  expect((await page.request.get("/api/v1/admin/overview")).status()).toBe(401);

  const operatorEmail = `admin-${randomUUID()}@example.test`;
  await signIn(page, operatorEmail);
  await page.getByRole("button", { name: "Skip to Home" }).click();
  await expect(page).toHaveURL("/");
  await page.goto("/admin");
  await expect(
    page.getByText("Administrator access is required."),
  ).toBeVisible();
  expect((await page.request.get("/api/v1/admin/accounts")).status()).toBe(403);

  const memberContext = await browser.newContext({ baseURL });
  try {
    const member = await memberContext.newPage();
    const memberEmail = `member-${randomUUID()}@example.test`;
    await signIn(member, memberEmail);
    await member.getByRole("button", { name: "Skip to Home" }).click();
    await expect(member).toHaveURL("/");
    await member.goto("/settings");
    await expect(
      member.getByRole("heading", { name: "Settings" }),
    ).toBeVisible();
    const name = `M7C Member ${randomUUID().slice(0, 8)}`;
    const context = await (
      await member.request.get("/api/v1/auth/context")
    ).json();
    expect(
      (
        await member.request.patch("/api/v1/me", {
          headers: { Origin: baseURL!, "X-FinFetch-CSRF": context.csrf },
          data: { name, theme: "system", email_alerts: false },
        })
      ).status(),
    ).toBe(200);

    execFileSync(
      "uv",
      ["run", "--locked", "python", "-c", setup, operatorEmail],
      {
        cwd: resolve("../backend"),
        env: {
          ...process.env,
          FINFETCH_AUTH_FIXTURES: "true",
          FINFETCH_AI_FIXTURES: "true",
          FINFETCH_GEMINI_PROBE_ENABLED: "false",
        },
        stdio: "pipe",
      },
    );
    await page.reload();
    await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
    await signIn(page, operatorEmail, "/admin");
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "System readiness" }),
    ).toBeVisible();
    const nav = page.getByRole("navigation", { name: "Admin sections" });
    async function reviewView(section: string) {
      for (const [width, theme] of [
        [1440, "light"],
        [390, "dark"],
      ] as const) {
        await page.setViewportSize({ width, height: 900 });
        await page
          .getByRole("radio", { name: theme === "light" ? "Light" : "Dark" })
          .press("Space");
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth),
        ).toBe(width);
        await axe(page);
        await page.screenshot({
          path: testInfo.outputPath(`${section}-${width}-${theme}.png`),
          fullPage: true,
        });
      }
    }
    for (const [width, theme] of [
      [1440, "light"],
      [1440, "dark"],
      [768, "light"],
      [390, "light"],
      [390, "dark"],
      [320, "light"],
    ] as const) {
      await page.setViewportSize({ width, height: 900 });
      await page
        .getByRole("radio", { name: theme === "light" ? "Light" : "Dark" })
        .press("Space");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      await axe(page);
      if (width === 1440 || width === 390) {
        await page.screenshot({
          path: testInfo.outputPath(`admin-${width}-${theme}.png`),
          fullPage: true,
        });
      }
    }
    await page.emulateMedia({ colorScheme: "dark" });
    await page.getByRole("radio", { name: "System" }).press("Space");
    await expect(page.locator("html")).not.toHaveAttribute("data-theme", /.+/);
    expect(
      await page
        .locator("html")
        .evaluate((root) => getComputedStyle(root).colorScheme),
    ).toBe("dark");

    await nav.getByRole("button", { name: "Users" }).click();
    await page.getByLabel("Search name or masked email").fill(name);
    await page.getByRole("button", { name: "Search", exact: true }).click();
    const trigger = page.getByRole("button", { name: "Details for " + name });
    await expect(trigger).toBeVisible();
    await reviewView("users");
    await trigger.focus();
    await page.keyboard.press("Enter");
    const detail = page.getByRole("dialog", { name });
    await expect(detail.getByRole("heading")).toBeFocused();
    await expect(detail.getByText("m***@example.test")).toBeVisible();
    await expect(detail.getByText(memberEmail)).toHaveCount(0);
    await axe(page);
    await page.keyboard.press("Escape");
    await expect(trigger).toBeFocused();
    await trigger.click();
    await detail.getByRole("button", { name: "Revoke sessions" }).click();
    const revoke = page.getByRole("dialog", { name: "Revoke sessions" });
    await expect(
      revoke.getByRole("button", { name: "Confirm revocation" }),
    ).toBeDisabled();
    await revoke.getByLabel("Reason").selectOption("session_security");
    await revoke.getByRole("button", { name: "Confirm revocation" }).click();
    await expect(page.getByText("Account sessions revoked.")).toBeVisible();
    const signedOut = await (
      await member.request.get("/api/v1/auth/context")
    ).json();
    expect(signedOut.account).toBeNull();

    await nav.getByRole("button", { name: "Data", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "Data capabilities" }),
    ).toBeVisible();
    await reviewView("data");
    await page.getByRole("button", { name: "Disable catalog-us" }).click();
    const disable = page.getByRole("dialog", { name: "Disable dataset" });
    await disable.getByLabel("Reason").selectOption("data_quality");
    await disable.getByRole("button", { name: "Disable dataset" }).click();
    await expect(page.getByText("Dataset disabled.")).toBeVisible();
    await page.getByRole("button", { name: "Enable catalog-us" }).click();
    const enable = page.getByRole("dialog", { name: "Enable dataset" });
    await enable.getByLabel("Reason").selectOption("rights_reviewed");
    await enable.getByRole("button", { name: "Enable dataset" }).click();
    await expect(page.getByText("Dataset enabled.")).toBeVisible();
    await axe(page);

    await nav.getByRole("button", { name: "Jobs", exact: true }).click();
    await page.getByLabel("Job status").selectOption("failed");
    await expect(
      page.getByRole("button", { name: "Details for account purge" }).first(),
    ).toBeVisible();
    await reviewView("jobs");
    await page
      .getByRole("button", { name: "Details for account purge" })
      .first()
      .click();
    const job = page.getByRole("dialog", { name: "Job details" });
    await expect(job.getByText("Attempts exhausted")).toBeVisible();
    await expect(job.getByText("3", { exact: true })).toBeVisible();
    await axe(page);
    await job.getByRole("button", { name: "Close" }).click();
    await nav.getByRole("button", { name: "Overview" }).click();
    await expect(
      page.getByText("Sessions revoked", { exact: true }).first(),
    ).toBeVisible();
    await expect(
      page.getByText("Dataset enabled", { exact: true }).first(),
    ).toBeVisible();

    await nav.getByRole("button", { name: "Data", exact: true }).click();
    await page
      .getByRole("button", {
        name: "Edit limits for Synthetic FinFetch catalog",
      })
      .click();
    const quota = page.getByRole("dialog", { name: "Provider request limits" });
    await quota.getByLabel("Requests per minute").fill("2");
    await quota.getByLabel("Requests per day").fill("5");
    await quota.getByLabel("Reason").selectOption("quota_review");
    await axe(page);
    await quota.getByRole("button", { name: "Apply limits" }).click();
    await expect(page.getByText("Provider quota updated.")).toBeVisible();
    await expect(
      page.getByText(/Shared request budget \d+\/2 this minute, \d+\/5 today/),
    ).toBeVisible();
    await page
      .getByRole("button", {
        name: "Edit limits for Synthetic FinFetch catalog",
      })
      .click();
    await quota.getByLabel("Requests per minute").fill("");
    await quota.getByLabel("Requests per day").fill("");
    await quota.getByLabel("Reason").selectOption("quota_review");
    await quota.getByRole("button", { name: "Apply limits" }).click();
    await expect(
      page.getByText(
        /Shared request budget \d+\/10 this minute, \d+\/50 today/,
      ),
    ).toBeVisible();

    await page
      .getByRole("button", { name: "Suspend Synthetic FinFetch catalog" })
      .click();
    const suspended = page.getByRole("dialog", { name: "Suspend provider" });
    await suspended.getByLabel("Reason").selectOption("provider_outage");
    await suspended.getByRole("button", { name: "Suspend provider" }).click();
    await expect(page.getByText("Provider suspended.")).toBeVisible();
    await page
      .getByRole("button", { name: "Resume Synthetic FinFetch catalog" })
      .click();
    const resumed = page.getByRole("dialog", { name: "Resume provider" });
    await resumed.getByLabel("Reason").selectOption("rights_reviewed");
    await resumed.getByRole("button", { name: "Resume provider" }).click();
    await expect(page.getByText("Provider resumed.")).toBeVisible();

    await nav.getByRole("button", { name: "Jobs", exact: true }).click();
    await page.getByLabel("Job status").selectOption("failed");
    await page
      .getByRole("button", { name: "Details for catalog ingestion" })
      .first()
      .click();
    await job.getByRole("button", { name: "Retry job" }).click();
    const retry = page.getByRole("dialog", { name: "Retry failed job" });
    await retry.getByLabel("Reason").selectOption("recovery_review");
    await retry.getByRole("button", { name: "Queue retry" }).click();
    await expect(page.getByText("Job retry queued.")).toBeVisible();

    await page.getByRole("button", { name: "Schedule cleanup" }).click();
    const cleanup = page.getByRole("dialog", { name: "Schedule cleanup" });
    await cleanup.getByLabel("Reason").selectOption("retention_cleanup");
    await cleanup.getByRole("button", { name: "Queue cleanup" }).click();
    await expect(
      page.getByText(
        /Cleanup queued for the local worker|Cleanup is already queued/,
      ),
    ).toBeVisible();
    await page.getByLabel("Job status").selectOption("pending");
    await expect(
      page.getByRole("button", { name: "Details for operational cleanup" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
    await expect(nav).toHaveCount(0);
  } finally {
    await memberContext.close();
  }
});

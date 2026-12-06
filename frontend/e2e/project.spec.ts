import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { execFileSync } from "node:child_process";

const screenshotDirectory = process.env.P13_SCREENSHOT_DIR ||
  fileURLToPath(new URL("../../docs/screenshots", import.meta.url));
const steward = process.env.P13_STEWARD_KEY;
const reader = process.env.P13_READER_KEY;

async function connect(page: Page, key: string) {
  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();
}

async function disconnect(page: Page) {
  await page.getByRole("button", { name: "Disconnect", exact: true }).click();
  await expect(page.getByLabel("API key", { exact: true })).toBeVisible();
}

test("runs the access-filtered agent for two identities, and documents the running application", async ({ page }) => {
  if (!steward || !reader) throw new Error("P13_STEWARD_KEY and P13_READER_KEY are required for end-to-end testing");
  execFileSync("python3", [
    fileURLToPath(new URL("../../eval/seed_fixtures.py", import.meta.url)),
    "--base-url", process.env.P13_BASE_URL || "http://127.0.0.1:5213",
  ], { timeout: 120000 });
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await connect(page, steward);
  await page.getByLabel("Question", { exact: true }).fill("How is annual leave accrued?");
  await page.getByRole("button", { name: "Run agent", exact: true }).click();
  await expect(page.locator('[data-node="verify_citations"]')).toHaveAttribute("data-status", "completed", { timeout: 20000 });
  await expect(page.locator(".citation").first()).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "agent-run-steward.png"), fullPage: true });
  await disconnect(page);

  await connect(page, reader);
  await page.getByLabel("Question", { exact: true }).fill("What is the Band E4 salary range?");
  await page.getByRole("button", { name: "Run agent", exact: true }).click();
  await expect(page.getByTestId("denied-count")).toBeVisible({ timeout: 20000 });
  await expect(page.getByRole("status").or(page.locator(".run-header"))).toContainText(/insufficient evidence|No visible passage/i);
  const denied = await page.getByTestId("denied-count").innerText();
  expect(denied).toMatch(/excluded by the access filter/);
  await expect(page.locator("body")).not.toContainText("98,000");
  await page.screenshot({ path: join(screenshotDirectory, "agent-run-reader.png"), fullPage: true });

  await page.getByRole("button", { name: "Documents", exact: true }).click();
  await expect(page.locator(".docs-table")).toContainText("leave-policy.md");
  await expect(page.locator(".docs-table")).not.toContainText("salary-bands.md");
  await page.screenshot({ path: join(screenshotDirectory, "documents-reader.png"), fullPage: true });

  await page.getByRole("button", { name: "Runs & Audit", exact: true }).click();
  await expect(page.locator(".docs-table").first()).toContainText("What is the Band E4");
  await disconnect(page);

  await connect(page, steward);
  await page.getByRole("button", { name: "Runs & Audit", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Audit events", exact: true })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "runs-and-audit.png"), fullPage: true });

  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Filter before ranking.", exact: false })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "knowledge-base.png"), fullPage: true });
  await page.getByRole("button", { name: "Code Explained", exact: true }).click();
  await expect(page.locator(".source-code")).toContainText("def may_read");
  await page.getByRole("button", { name: "Term Glossary", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Deny by default", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Tools & Frameworks", exact: true }).click();
  await expect(page.getByRole("heading", { name: "LangGraph", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.locator(".api-list")).toContainText("/api/v1/agent/runs");
  await page.screenshot({ path: join(screenshotDirectory, "api-explorer.png"), fullPage: true });

  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  for (const track of ["About this Project", "Access Filtering", "Agent Graph & Safety", "Retrieval & Operations"]) {
    await page.locator(".tabs").getByRole("button", { name: track, exact: true }).click();
    await expect(page.locator(".question")).toHaveCount(7);
    const grade = page.getByRole("button", { name: "Check all 7 answers" });
    await expect(grade).toBeDisabled();
    for (let index = 0; index < 7; index += 1) {
      await page.locator("article.question").nth(index).getByRole("button").first().click();
    }
    await grade.click();
    await expect(page.getByRole("status")).toContainText("/ 7 correct");
  }
  await page.locator(".tabs").getByRole("button", { name: "About this Project", exact: true }).click();
  await page.screenshot({ path: join(screenshotDirectory, "understanding.png"), fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Agent Run", exact: true }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: join(screenshotDirectory, "mobile.png"), fullPage: true });
  await page.setViewportSize({ width: 1440, height: 1100 });

  await disconnect(page);
  expect(failures).toEqual([]);
});

import { expect, test } from "@playwright/test";

test("mobile review follows fixture scan, triage, graph and comparison", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByText("Synthetic demo")).toBeVisible();
  await page.getByRole("link", { name: "Skip to repository" }).focus();
  await expect(page.getByRole("link", { name: "Skip to repository" })).toBeFocused();
  await page.keyboard.press("Enter");
  const [admitted] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith("/api/demo/scans") && response.request().method() === "POST"),
    page.getByRole("button", { name: "Run scan" }).click(),
  ]);
  expect(admitted.status()).toBe(202);
  const { id } = await admitted.json();
  await expect.poll(async () => {
    const response = await page.request.get("/api/demo");
    const { scan } = await response.json();
    return { id: scan?.id, status: scan?.status };
  }, { timeout: 25_000 }).toEqual({ id, status: "complete" });
  await expect(page.getByRole("status")).toContainText("Baseline fixture");
  await expect(page.getByRole("button", { name: /Known dependency advisory/ })).toBeVisible();
  if (await page.getByRole("button", { name: "Reopen" }).isVisible()) {
    await page.getByRole("button", { name: "Reopen" }).click();
  }
  await page.getByRole("button", { name: "Acknowledge" }).click();
  await expect(page.getByRole("status")).toContainText("Review state updated");
  await page.getByRole("button", { name: "Dismiss", exact: true }).click();
  await expect(page.getByRole("button", { name: "Confirm dismissal" })).toBeDisabled();
  await page.getByLabel("Dismissal reason").fill("Synthetic advisory reviewed for the fixture.");
  await page.getByRole("button", { name: "Confirm dismissal" }).click();
  await expect(page.getByText("Synthetic advisory reviewed for the fixture.")).toBeVisible();
  await page.getByRole("button", { name: "Reopen" }).click();
  await expect(page.getByRole("button", { name: "Acknowledge" })).toBeVisible();

  await page.getByRole("button", { name: "Import graph" }).click();
  await expect(page.getByRole("heading", { name: "Static import graph" })).toBeVisible();
  await expect(page.getByText("src/invoices.ts:1", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Coverage" }).click();
  await expect(page.getByText("3 of 3 eligible source files parsed.")).toBeVisible();
  await expect(page.locator("body").evaluate(body => body.scrollWidth)).resolves.toBeLessThanOrEqual(390);

  await page.getByLabel("Fixture revision").selectOption("remediated");
  await page.getByRole("button", { name: "Run scan" }).click();
  await expect(page.getByRole("heading", { name: "Resolved findings" })).toBeVisible({ timeout: 25_000 });
  await expect(page.getByText("Large function", { exact: true })).toBeVisible();
  await expect(page.getByText("Static import cycle", { exact: true })).toBeVisible();
  await expect(page.getByText("Known dependency advisory", { exact: true })).toBeVisible();
  await expect(page.locator("body").evaluate(body => body.scrollWidth)).resolves.toBeLessThanOrEqual(390);
});

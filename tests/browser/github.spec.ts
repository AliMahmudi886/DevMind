import { expect, test } from "@playwright/test";

const sha = "1".repeat(40);
const older = "2".repeat(40);
const ownerKey = "fixture-owner-key-" + "7".repeat(32);

test("unconfigured GitHub sandbox leaves fixture mode accessible", async ({ page }) => {
  await page.goto("/github");
  await expect(page.getByRole("heading", { name: "GitHub App setup required" })).toBeVisible();
  await page.getByRole("link", { name: "Fixture demo" }).click();
  await expect(page.getByText("Synthetic demo")).toBeVisible();
});

test("sandbox displays SHA-pinned source and hides results after disconnect", async ({ page }) => {
  let connected = true;
  await page.route("**/api/github/config", route => route.fulfill({ json: { enabled: true } }));
  await page.route("**/api/github", route => {
    expect(route.request().headers().authorization).toBe("Bearer " + ownerKey);
    if (!connected) return route.fulfill({ json: { mode: "github", connection: "disconnected", scan: null } });
    return route.fulfill({ json: {
      mode: "github", connection: "connected", repository: "octocat/example", branch: "main",
      baselines: [{ sha: older, finished_at: "2026-12-01T10:00:00Z" }],
      scan: { id: "synthetic", revision: "github", status: "partial", attempts: 1, branch: "main", expected_snapshot: sha,
        report: { snapshot: sha, status: "partial", coverage: { parsed: 1, eligible: 1 },
          graph: { edges: [] }, findings: [{
            fingerprint: "a".repeat(64), rule: "TS.FUNCTION_SIZE", version: 1, title: "Large function",
            category: "Maintainability", severity: "medium", confidence: "high", path: "src/long name.ts",
            symbol: "work", start: 5, end: 70, evidence: ["66 lines."], rationale: "Review splitting the function.",
            remediation: "Extract a helper.", verification: "Rerun the scan.", triage: { state: "open" },
          }] },
      },
    } });
  });
  await page.route("**/api/github/comparison", route => {
    expect(route.request().postDataJSON()).toEqual({ baseline: older, head: sha });
    return route.fulfill({ json: { available: true, baseline: older, current: sha, new: 0, recurring: 1,
      resolved: [], unverified: [{ title: "Prior import cycle", path: "src/old.ts" }] } });
  });
  await page.route("**/api/github/disconnect", route => {
    connected = false;
    return route.fulfill({ json: { connection: "disconnected" } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/github");
  await page.getByLabel("Local owner key").fill(ownerKey);
  await page.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.getByRole("status")).toContainText("partial");
  await expect(page.getByRole("link", { name: /src\/long name/ })).toHaveAttribute(
    "href", "https://github.com/octocat/example/blob/" + sha + "/src/long%20name.ts#L5-L70");
  await page.getByRole("button", { name: "Comparison" }).click();
  await page.getByRole("button", { name: "Compare snapshots" }).click();
  await expect(page.getByRole("heading", { name: "Unverified findings" })).toBeVisible();
  await expect(page.getByText("Prior import cycle")).toBeVisible();
  await page.getByRole("button", { name: "Disconnect repository" }).click();
  await page.getByRole("button", { name: "Confirm disconnect" }).click();
  await expect(page.getByRole("heading", { name: "No selected repository" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Large function" })).toHaveCount(0);
  expect(await page.locator("body").evaluate(body => body.scrollWidth)).toBeLessThanOrEqual(390);
});

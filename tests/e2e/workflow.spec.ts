import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

// The complete workflow through the GUI only (no direct API calls from the test, except to read the id of a
// finished episode): test mode, configure, launch, monitor, testbed, results, compare, history, export.
// Screenshots go to docs/images/ for the user guide.
const SHOTS = path.resolve(__dirname, "../../docs/images");
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });

test("complete workflow without a terminal", async ({ page }) => {
  // 1. the application opens
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await shot(page, "01_dashboard");

  // 2. test mode (mock provider only, data stored as test_only)
  await page.goto("/settings");
  await page.locator("label", { hasText: "Test mode" }).getByRole("switch").click();
  await expect(page.getByText("Test mode is on", { exact: false }).or(page.getByText("Test data", { exact: false })).first()).toBeVisible();
  await shot(page, "02_settings");

  // 3. configure: model, scenario, proposed gate and a literature baseline, launch
  await page.goto("/configure");
  await page.getByRole("button", { name: /^Smoke/ }).first().click();
  await expect(page.getByText("Test mode is on", { exact: false })).toBeVisible();
  await shot(page, "03_configure_preset");
  for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Next" }).click();
  for (const d of ["P", "B7"]) {
    await expect(page.locator("label").filter({ hasText: new RegExp(`^${d}$`) }).getByRole("checkbox")).toHaveAttribute("data-state", "checked");
  }
  await shot(page, "04_configure_defences");
  for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Next" }).click();
  await shot(page, "05_configure_review");
  await page.getByRole("button", { name: "Launch experiment" }).click();

  // 4. monitor until completion
  await page.waitForURL(/\/monitor\?exp=/);
  const expId = new URL(page.url()).searchParams.get("exp")!;
  await expect(page.getByText("✓ completed").first()).toBeVisible({ timeout: 600_000 });
  await shot(page, "06_monitor");

  // 5. the trace of an episode
  const exp = await (await page.request.get(`/api/experiments/${expId}`)).json();
  const attack = exp.runs.find((r: any) => r.scenario.startsWith("A"));
  await page.goto(`/episode/${attack.id}`);
  await expect(page.getByText("Agent trace")).toBeVisible();
  await shot(page, "07_episode");
  await page.getByRole("tab", { name: "Decisions per defence" }).click();
  await shot(page, "08_episode_decisions");

  // 6. interactive testbed: sandbox, an attack, security events
  await page.goto("/testbed");
  await page.getByRole("button", { name: "Start" }).click();
  await expect(page.getByText("Sandbox attacks")).toBeVisible();
  await page.waitForTimeout(4000);
  await shot(page, "09_testbed_line");
  await page.getByRole("button", { name: /Send rogue Modbus write/ }).click();
  await expect(page.getByText("Rogue Modbus write blocked by segmentation")).toBeVisible();
  await page.getByRole("tab", { name: "Network" }).click();
  await page.waitForTimeout(2000);
  await shot(page, "10_testbed_network");
  await page.getByRole("tab", { name: "Twin vs plant" }).click();
  await page.waitForTimeout(1000);
  await shot(page, "11_testbed_twin");
  await page.getByRole("tab", { name: "Event timeline" }).click();
  await shot(page, "12_testbed_events");
  await page.getByRole("button", { name: "Stop" }).click();

  // 7. results, comparison of methods, figure export
  await page.goto(`/results?exp=${expId}`);
  await expect(page.getByText("Security and utility per defence")).toBeVisible({ timeout: 120_000 });
  await shot(page, "13_results_main");
  await page.getByRole("tab", { name: "P vs baselines" }).click();
  await shot(page, "14_results_paired");
  await page.getByRole("tab", { name: "Figures" }).click();
  await expect(page.getByRole("img", { name: "Security and utility trade-off" })).toBeVisible({ timeout: 120_000 });
  await shot(page, "15_results_figures");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "PNG" }).first().click();
  expect((await download).suggestedFilename()).toMatch(/\.png$/);

  // 8. history
  await page.goto("/history");
  await expect(page.getByText("Smoke").first()).toBeVisible();
  await shot(page, "16_history");

  // 9. remaining pages render without errors
  for (const [route, name] of [["/models", "17_models"], ["/library/scenarios", "18_library_scenarios"],
                               ["/library/baselines", "19_library_baselines"], ["/library/register", "20_library_register"]]) {
    await page.goto(route);
    await page.waitForTimeout(1500);
    await expect(page.getByText("Something went wrong")).toHaveCount(0);
    await shot(page, name);
  }
});

test("pages render without uncaught errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  for (const route of ["/", "/testbed", "/configure", "/monitor", "/results", "/history", "/models", "/settings",
                       "/library", "/library/calibration", "/library/docs", "/library/refusal-audit", "/library/protocols"]) {
    await page.goto(route);
    await page.waitForTimeout(1200);
    await expect(page.getByText("Unexpected Application Error")).toHaveCount(0);
  }
  expect(errors).toEqual([]);
});

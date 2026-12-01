import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { execSync } from "node:child_process";
import { existsSync } from "node:fs";

const DEMO_HARD = "rv32_soc_bug_014-20261124-074806-c1a2";

async function noSeriousA11yIssues(page: import("@playwright/test").Page) {
  const r = await new AxeBuilder({ page }).analyze();
  const serious = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);
}

test("queue: filter, keyboard, open a case in replay", async ({ page }) => {
  await page.goto("/?scope=all");
  await expect(page.getByTestId("queue-row").first()).toBeVisible();
  await page.keyboard.press("/");
  await page.keyboard.type("rv32_soc_bug_014");
  await expect(page.getByTestId("queue-row")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("replay-banner")).toContainText("REPLAY · recorded");
  await expect(page.getByTestId("replay-banner")).toContainText("no live agent");
});

test("replay: step through the timeline, waveform, approve disabled", async ({ page }) => {
  await page.goto(`/run/${DEMO_HARD}`);
  await expect(page.getByTestId("replay-banner")).toBeVisible();
  await page.getByRole("button", { name: "Restart replay" }).click();
  await page.getByRole("button", { name: "Pause replay" }).click();
  const before = await page.getByText(/event \d+ of \d+/).textContent();
  await page.getByTestId("step-forward").click();
  await page.getByTestId("step-forward").click();
  await expect(page.getByText(/event \d+ of \d+/)).not.toHaveText(before || "");
  await page.getByRole("button", { name: "Jump to the end" }).click();
  await expect(page.getByTestId("pip-status")).toHaveText("Checks pass");
  await page.getByRole("tab", { name: "Waveform" }).click();
  await expect(page.getByText("Icarus Verilog 12 (4-state)")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("approve")).toBeDisabled();
  await expect(page.getByText("Replays are read-only: approval is disabled")).toBeVisible();
});

test("waveform windows load in under 300 ms once simulated", async ({ request }) => {
  const url = `/api/runs/${DEMO_HARD}/waveform?signals=pcpi_insn,out_data&start=2300&end=2410`;
  expect((await request.get(url)).ok()).toBeTruthy();         // first call may simulate
  const t0 = Date.now();
  expect((await request.get(url)).ok()).toBeTruthy();
  expect(Date.now() - t0).toBeLessThan(300);
});

test("queue of 500 cases stays virtualized and scrolls", async ({ page }) => {
  const rows = Array.from({ length: 500 }, (_, i) => ({
    case_id: `case_${String(i).padStart(3, "0")}`, split: "test", design: "fifo", tier: "normal", run_id: `case_${i}-20261124-000000-abcd`,
    outcome: "fixed", model: "gpt-6-luna", confidence: "high", stage: "sim", signature: `sig ${i % 40}`, first_seen: Date.now() / 1000,
    last_run: Date.now() / 1000, runs: 1, owner: "", tag: "KNOWN", age_s: 60 }));
  await page.route("**/api/queue", (r) => r.fulfill({ json: { rows } }));
  await page.goto("/?scope=all");
  await expect(page.getByText("500 cases")).toBeVisible();
  expect(await page.getByTestId("queue-row").count()).toBeLessThan(80);   // only visible rows are in the DOM
  const t0 = Date.now();
  for (let i = 0; i < 20; i++) await page.getByTestId("queue-scroller").evaluate((el) => { el.scrollTop += 900; });
  await expect(page.getByText("case_499")).toBeVisible();
  expect(Date.now() - t0).toBeLessThan(3000);
});

for (const theme of ["light", "dark"] as const) {
  test(`accessibility (${theme}): queue, case, results`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem("fm.theme", t), theme);
    await page.goto("/?scope=all");
    await expect(page.getByTestId("queue-row").first()).toBeVisible();
    await noSeriousA11yIssues(page);
    await page.goto(`/run/${DEMO_HARD}`);
    await expect(page.getByTestId("replay-banner")).toBeVisible();
    await noSeriousA11yIssues(page);
    await page.goto("/results");
    await expect(page.getByRole("heading", { name: "By tier", exact: true })).toBeVisible();
    await noSeriousA11yIssues(page);
  });
}

test("live run on gpt-6-luna: verify, then approve creates the branch", async ({ page, request }) => {
  test.skip(!!process.env.FM_SKIP_LIVE, "FM_SKIP_LIVE set (no API calls)");
  test.skip(!process.env.OPENAI_API_KEY && !existsSync("../.env"), "no API key configured (.env missing), so no live run");
  const r = await request.post("/api/live", { data: { case_id: "fifo_bug_006", model: "dev" } });
  const { run_id } = await r.json();
  await page.goto(`/run/${run_id}`);
  await expect(page.getByTestId("replay-banner")).toHaveCount(0);           // live, not a replay
  await expect(page.getByTestId("approve")).toBeEnabled({ timeout: 110_000 });
  await expect(page.getByTestId("pip-status")).toHaveText("Ready for your review");
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("pip-status")).toHaveText("Checks pass", { timeout: 30_000 });
  const branches = execSync(`git -C ../runs/${run_id}/work branch --list "flowmedic/*"`).toString();
  expect(branches).toContain("flowmedic/fix-fifo_bug_006");
});

test("graph tab renders the agent's path on the rv32_soc replay", async ({ page }) => {
  await page.goto(`/run/${DEMO_HARD}?tab=graph`);
  await expect(page.getByTestId("graph-canvas").locator(".react-flow__node").first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByLabel(/step 1 of the agent's path/)).toBeVisible();
  await page.getByTestId("graph-canvas").locator(".react-flow__node", { hasText: "instr_mulhu" }).click();
  await expect(page.getByRole("complementary", { name: "Selected signal" })).toContainText("picorv32_pcpi_mul");
  await page.getByRole("button", { name: "Open source at this line" }).click();
  await expect(page.getByRole("tab", { name: "Source" })).toHaveAttribute("data-state", "active");
});

test("compare view: one-shot with 24k context left the core out", async ({ page }) => {
  await page.goto("/compare/rv32_soc_bug_014?model=gpt-6.2-sol");
  await expect(page.getByRole("heading", { name: "One-shot, 24k-token context" })).toBeVisible();
  await expect(page.getByText("left out: rtl/picorv32.v")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Agent", exact: true })).toBeVisible();
});

test("explorer: a cell opens that run's replay", async ({ page }) => {
  await page.goto("/results");
  const cell = page.getByTestId("explorer-cell").first();
  await cell.scrollIntoViewIfNeeded();
  await cell.click();
  await expect(page).toHaveURL(/\/run\//);
  await expect(page.getByTestId("replay-banner")).toBeVisible();
});

test("guided demo runs start to finish offline", async ({ page }) => {
  await page.route("https://**", (r) => r.abort());          // nothing leaves the machine
  await page.goto("/demo");
  // every step must show its content, not just advance the counter
  const content: Record<number, () => Promise<void>> = {
    1: () => expect(page.getByTestId("queue-row").first()).toBeVisible(),
    2: () => expect(page.getByTestId("system-map")).toBeVisible(),
    3: () => expect(page.locator(".react-flow__node").first()).toBeVisible({ timeout: 30_000 }),
    4: () => expect(page.getByRole("heading", { name: "out_data takes the wrong value at cycle 2496" })).toBeVisible({ timeout: 90_000 }),
    5: () => expect(page.getByTestId("approve")).toBeVisible(),
    6: () => expect(page.getByRole("heading", { name: "One-shot, 24k-token context" })).toBeVisible(),
    7: () => expect(page.getByRole("heading", { name: "Cost against fix rate, by tier" })).toBeVisible(),
    8: () => expect(page.getByRole("heading", { name: "Failed chip runs, diagnosed." })).toBeVisible(),
  };
  await expect(page.getByTestId("demo-step")).toHaveText(/^1 \/ 8$/);
  await content[1]();
  for (let i = 2; i <= 8; i++) {
    await page.keyboard.press("ArrowRight");
    await expect(page.getByTestId("demo-step")).toHaveText(new RegExp(`^${i} / 8$`));
    await content[i]();
  }
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByTestId("demo-step")).toHaveText(/^7 \/ 8$/);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("demo-bar")).toHaveCount(0);
});

test("showcase: real screenshots, footnoted numbers, no serious axe violations", async ({ page }) => {
  await page.goto("/showcase");
  await expect(page.getByRole("heading", { name: "Failed chip runs, diagnosed." })).toBeVisible();
  await expect(page.getByRole("heading", { name: "The numbers." })).toBeVisible();
  for (const name of ["graph", "escalation", "gate", "results"]) {
    const ok = await page.evaluate(async (n) => (await fetch(`/showcase/${n}-light.png`)).ok, name);
    expect(ok, `${name} screenshot exists (run make showcase)`).toBe(true);
  }
  await expect(page.locator("#fn-2")).toContainText("McNemar");
  const r = await new AxeBuilder({ page }).analyze();
  expect(r.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id)).toEqual([]);
});

test("system map page lights components in sync with the replay", async ({ page }) => {
  await page.goto(`/system/${DEMO_HARD}`);
  const map = page.getByTestId("system-map");
  await expect(map).toBeVisible();
  await page.getByLabel("Replay position").fill("0");
  await expect(map.locator("[data-active]")).toHaveCount(0);
  await page.getByLabel("Replay position").fill("12");
  await expect(map.locator("[data-active]").first()).toBeVisible();
  await expect(map.locator('[data-component="docker"] text').nth(1)).toContainText(/call/);
});

test("case view: consulted panel is collapsed by default; false fix names hidden categories only", async ({ page }) => {
  await page.goto("/run/alu_bug_401-20261124-073805-bd48");
  const ff = page.getByTestId("false-fix");                 // the run ships in traces/ui_runs.tar.gz
  await expect(ff).toBeVisible();
  await expect(ff).toContainText("Caught by hidden test categories: boundaries, random");
  await expect(ff).not.toContainText("expected");
  await page.goto(`/run/${DEMO_HARD}`);
  await expect(page.getByTestId("map-toggle")).toHaveAttribute("aria-pressed", "false");
  const consulted = page.getByTestId("consulted");
  if (await consulted.count()) await expect(consulted).not.toHaveAttribute("open", "");
});

test("results: the CirFix link opens the explorer filtered to CirFix", async ({ page }) => {
  await page.goto("/results");
  await page.getByRole("heading", { name: "Cost against fix rate, by tier" }).waitFor();
  const link = page.getByRole("link", { name: /CirFix cases in the explorer/ });
  if (!(await link.count())) test.skip(true, "no CirFix results in this checkout");
  await link.click();
  await expect(page).toHaveURL(/tier=cirfix/);
  await expect(page.getByRole("radio", { name: "CirFix" })).toHaveAttribute("aria-checked", "true");
});

test("triage bar: select with x, open waive with w, a reason is required (nothing written)", async ({ page }) => {
  await page.goto("/?scope=all");
  await page.getByTestId("queue-row").first().waitFor();
  await page.keyboard.press("x");
  const bar = page.getByTestId("triage-bar");
  await expect(bar).toContainText("1 selected");
  await page.keyboard.press("w");
  await expect(page.getByLabel("Waive")).toBeFocused();
  await expect(bar.getByRole("button", { name: "Apply" })).toBeDisabled();
  await page.keyboard.press("Escape");
  await bar.getByRole("button", { name: "Clear selection" }).click();
  await expect(bar).toHaveCount(0);
});

test("bins and audit pages load", async ({ page }) => {
  await page.goto("/bins");
  await expect(page.getByTestId("bin-row").first()).toBeVisible();
  await page.goto("/audit");
  await expect(page.getByRole("heading", { name: "Data scope" })).toBeVisible();
});

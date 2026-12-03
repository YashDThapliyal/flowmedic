// End-to-end tests for the V3 UI, run against the built UI served by the real FlowMedic server.
import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { execSync } from "node:child_process";
import { existsSync } from "node:fs";

export const DEMO_HARD = "rv32_soc_bug_014-20261124-074806-c1a2";

export async function noSeriousA11yIssues(page: Page) {
  const r = await new AxeBuilder({ page }).analyze();
  const serious = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);
}

test("shell: navigator inboxes, designs, Docker and spend footer, ⌘0 hides the navigator", async ({ page }) => {
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Navigator" });
  await expect(nav.getByRole("link", { name: /Review/ })).toBeVisible();
  for (const name of ["Needs input", "Investigating", "Not reproduced", "Approved", "Performance", "Audit"])
    await expect(nav.getByRole("link", { name: new RegExp(name) })).toBeVisible();
  await expect(nav.getByText(/Spend \$\d+\.\d\d of \$\d+\.\d\d cap/)).toBeVisible();
  await page.keyboard.press("Meta+0");
  await expect(nav).toHaveCount(0);
  await page.keyboard.press("Meta+0");
  await expect(page.getByRole("navigation", { name: "Navigator" })).toBeVisible();
});

test("shell: ⌘K finds a case by id", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "Navigator" }).waitFor();
  await page.keyboard.press("Meta+k");
  await page.getByPlaceholder("Go to case, signal, file").fill("rv32_soc_bug_014");
  await expect(page.locator("[cmdk-list]").getByRole("option", { name: /rv32_soc_bug_014/ })).toBeVisible();
});

test("waveform windows load in under 300 ms once simulated", async ({ request }) => {
  const url = `/api/runs/${DEMO_HARD}/waveform?signals=pcpi_insn,out_data&start=2300&end=2410`;
  expect((await request.get(url)).ok()).toBeTruthy();         // first call may simulate
  const t0 = Date.now();
  expect((await request.get(url)).ok()).toBeTruthy();
  expect(Date.now() - t0).toBeLessThan(300);
});

test("01 review: headline, grouped queue, arrow keys move the selection, Enter opens the case", async ({ page }) => {
  await page.goto("/?inbox=all");
  const queue = page.getByRole("region", { name: "Queue items" });
  await expect(queue.getByRole("option").first()).toBeVisible();
  await expect(queue.getByRole("listbox").first()).toBeVisible();               // one list per signature group
  const first = await queue.getByRole("option", { selected: true }).textContent();
  await queue.focus();
  await page.keyboard.press("ArrowDown");
  await expect(queue.getByRole("option", { selected: true })).not.toHaveText(first || "");
  await expect(page.getByRole("navigation", { name: "Investigation path" })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/run\/.+tab=evidence/);
});

test("01 review: default inbox greets and counts what needs attention", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText(/need(s)? your attention|Nothing needs your attention/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Run…" })).toBeVisible();
  await noSeriousA11yIssues(page);
});

test("02 investigation: path selects evidence, the strip shows the first wrong cycle, layout changes and Back keep context", async ({ page }) => {
  await page.goto(`/run/${DEMO_HARD}`);
  await expect(page.getByTestId("replay-banner")).toContainText("read-only");
  const path = page.getByRole("navigation", { name: "Investigation path" });
  await path.getByRole("button", { name: /Divergence/ }).click();
  await expect(page).toHaveURL(/ev=2/);
  await expect(page.getByRole("img", { name: /first wrong value at 2496/ })).toBeVisible({ timeout: 60_000 });
  await expect(page).toHaveURL(/cyc=2496/);
  await path.getByRole("button", { name: /Source/ }).click();                 // evidence 3: a source line
  await expect(page).toHaveURL(/ev=3/);
  await expect(page).toHaveURL(/cyc=2496/);                                    // the cycle is kept
  await page.keyboard.press("Meta+Alt+0");                                     // hide the inspector
  await expect(page.getByRole("complementary", { name: "Review inspector" })).toHaveCount(0);
  await expect(page).toHaveURL(/ev=3/);
  await page.keyboard.press("Meta+Alt+0");
  await page.goBack();
  await expect(page).toHaveURL(/ev=2/);                                        // Back restores the previous evidence
});

test("02 investigation: replays are read-only; Approve Fix stays disabled with the reason", async ({ page }) => {
  await page.goto(`/run/${DEMO_HARD}`);
  await expect(page.getByTestId("approve")).toBeDisabled();
  await expect(page.getByText("Replays are read-only. Approval needs a live run.")).toBeVisible();
  await expect(page.getByText(/keeps the fix on/)).toContainText("Nothing is merged.");
  await noSeriousA11yIssues(page);
});

test("02 investigation: a run waiting for review stays on screen; its status stream does not reload it in a loop", async ({ page }) => {
  // Present a recorded run as a live one paused at review, with a stream that replays events and repeats its state.
  let loads = 0;
  await page.route(`**/api/runs/${DEMO_HARD}`, async (route) => {
    loads++;
    const res = await route.fetch();
    await route.fulfill({ response: res, json: { ...(await res.json()), live: true, awaiting_review: true } });
  });
  const state = 'event: state\ndata: {"awaiting_review": true}\n\n';
  await page.route(`**/api/runs/${DEMO_HARD}/stream`, (route) => route.fulfill({
    contentType: "text/event-stream", body: 'data: {"type": "info", "t": 0, "text": "replayed"}\n\n' + state.repeat(6) }));
  await page.goto(`/run/${DEMO_HARD}?tab=evidence`);
  const title = page.getByRole("heading", { level: 2, name: /swap MULHSU and MULHU/ });
  await expect(title).toBeVisible();
  await page.evaluate(() => {          // count frames where the run's view is gone (the visible flicker)
    const w = window as unknown as { blanks: number };
    w.blanks = 0;
    new MutationObserver(() => { if (!document.querySelector("h2.t-headline")) w.blanks++; }).observe(document.body, { subtree: true, childList: true });
  });
  const before = loads;
  await page.waitForTimeout(3000);
  expect(await page.evaluate(() => (window as unknown as { blanks: number }).blanks)).toBe(0);
  expect(loads - before).toBeLessThanOrEqual(2);       // at most the reconnect's single reload, not one every 0.5 s
});

test("03 waveform + source: focus layout, first wrong value, With Fix keeps the line, transitions offer Go to driver", async ({ page }) => {
  await page.goto(`/run/${DEMO_HARD}?ev=2`);
  await page.getByRole("button", { name: "Open in Waveform" }).click();
  await expect(page).toHaveURL(/tab=waveform/);
  await expect(page.getByRole("complementary", { name: "Review inspector (collapsed)" })).toBeVisible();   // focus layout: icon rail
  await expect(page.getByRole("region", { name: "Failure queue" })).toHaveCount(0);
  await expect(page.getByText(/First wrong value at 2496 · test checked at 5700/)).toBeVisible({ timeout: 60_000 });
  const following = page.getByLabel("Following");
  await expect(following).toContainText("Evidence 2");
  await expect(following).toContainText("cycle 2496");
  await page.getByRole("tablist", { name: "Source revision" }).getByRole("tab", { name: "With Fix" }).click();
  await expect(page).toHaveURL(/rev=fix/);
  await expect(following).toContainText("picorv32.v:2231");                    // the line is kept
  await page.getByRole("tablist", { name: "Source revision" }).getByRole("tab", { name: "Original" }).click();
  await page.locator('svg[role="img"] rect.cursor-pointer').first().click();
  await expect(page.getByRole("dialog", { name: "Transition" })).toContainText(/cycle \d+/);
});

test("04 repair review: unified diff, side by side, checks and visible tests before and with the fix", async ({ page }) => {
  await page.goto(`/run/${DEMO_HARD}?ev=2`);
  await page.getByRole("tablist", { name: "Case views" }).getByRole("tab", { name: "Diff" }).click();
  await expect(page.getByRole("heading", { name: /Two lines change in picorv32\.v/ })).toBeVisible();
  const unified = page.getByRole("table", { name: "Unified diff" });
  await expect(unified.getByRole("row").filter({ hasText: "instr_mulhsu" }).first()).toBeVisible();
  await page.getByRole("tablist", { name: "Diff layout" }).getByRole("tab", { name: "Side by Side" }).click();
  await expect(page.getByLabel("Side-by-side diff")).toBeVisible();
  await expect(page.getByRole("row", { name: /muldiv/ })).toContainText("Pass · newly");
  await expect(page.getByRole("row", { name: /Simulation · Icarus/ })).toContainText("1 test failing");
  await page.goBack();
  await expect(page).toHaveURL(/ev=2/);
  await expect(page).not.toHaveURL(/tab=diff/);
});

test("05 live: a cheap live run streams, waits at review, and Approve Fix keeps the fix on its branch", async ({ page, request }) => {
  test.skip(!!process.env.FM_SKIP_LIVE, "FM_SKIP_LIVE set (no API calls)");
  test.skip(!process.env.OPENAI_API_KEY && !existsSync("../.env"), "no API key configured (.env missing), so no live run");
  const r = await request.post("/api/live", { data: { case_id: "fifo_bug_006", model: "dev" } });
  const { run_id } = await r.json();
  await page.goto(`/run/${run_id}`);
  await expect(page.getByTestId("replay-banner")).toHaveCount(0);                       // live, not a replay
  await expect(page.getByRole("list", { name: "Stages" })).toBeVisible();
  await expect(page.getByText(/^Now · attempt \d/)).toBeVisible();
  await expect(page.getByTestId("approve")).toBeEnabled({ timeout: 150_000 });           // verified, waiting at review
  await page.getByTestId("approve").click();
  await expect(page.getByRole("status")).toContainText("Its fix is on flowmedic/fix-fifo_bug_006", { timeout: 30_000 });
  const branches = execSync(`git -C ../runs/${run_id}/work branch --list "flowmedic/*"`).toString();
  expect(branches).toContain("flowmedic/fix-fifo_bug_006");
});

test("06 escalation: the question is the headline; three ways forward; waive needs a reason (nothing written)", async ({ page }) => {
  await page.goto("/?inbox=input");
  await page.getByRole("region", { name: "Queue items" }).getByRole("option").first().dblclick();
  await expect(page.getByText("Decision needed")).toBeVisible();
  await expect(page.getByRole("heading", { level: 2 })).toContainText("?");
  const proceed = page.getByRole("region", { name: "How to proceed" });
  for (const name of ["Start Run with Note…", "Assign…", "Waive…"]) await expect(proceed.getByRole("button", { name })).toBeVisible();
  await proceed.getByRole("button", { name: "Waive…" }).click();
  await expect(page.getByRole("dialog").getByRole("button", { name: "Waive" })).toBeDisabled();   // a reason is required
  await page.keyboard.press("Escape");
  await expect(page.getByRole("complementary", { name: "Review inspector" })).toContainText("Ownership");
  await noSeriousA11yIssues(page);
});

test("07 performance: charts filter the explorer, rows open replays, Agent vs. one-shot drills into Compare", async ({ page }) => {
  await page.goto("/performance");
  await expect(page.getByRole("heading", { name: "Reliability" })).toBeVisible();
  await expect(page.getByText(/of \d+ \d+–\d+%/).first()).toBeVisible();                 // k of n with a 95% interval
  await page.getByRole("button", { name: /^Escalated \d+/ }).click();
  const explorer = page.getByRole("region", { name: "Evaluation explorer" });
  await expect(explorer).toContainText("Filtered to Escalated");
  await page.getByLabel("Condition").selectOption("full");
  await expect(page).toHaveURL(/condition=full/);
  await page.getByRole("link", { name: "Agent vs. one-shot" }).click();
  await page.getByRole("region", { name: "Evaluation explorer" }).getByRole("button", { name: "Compare" }).first().click();
  await expect(page).toHaveURL(/\/performance\/compare\//);
  await expect(page.getByRole("region", { name: "Agent" })).toBeVisible();
  await noSeriousA11yIssues(page);
});

test("audit: its own view lists actions, spend and scope", async ({ page }) => {
  await page.goto("/audit");
  await expect(page.getByRole("heading", { name: "Audit", level: 2 })).toBeVisible();
  await expect(page.getByText("Benchmark spend by model")).toBeVisible();
  await expect(page.getByText(/never reads the hidden answers/)).toBeVisible();
});

for (const theme of ["light", "dark"] as const) {
  test(`accessibility (${theme}): review, investigation, waveform + source, repair, escalation, performance`, async ({ browser }) => {
    const ctx = await browser.newContext({ colorScheme: theme });
    const page = await ctx.newPage();
    for (const path of ["/", `/run/${DEMO_HARD}?ev=2`, `/run/${DEMO_HARD}?tab=waveform&ev=2`, `/run/${DEMO_HARD}?tab=diff`, "/performance", "/audit"]) {
      await page.goto(path);
      await page.waitForTimeout(1500);
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await noSeriousA11yIssues(page);
    }
    await ctx.close();
  });
}

test("demo path: rv32_soc_bug_014 live, from the Review inbox to Approve Fix", async ({ page }) => {
  test.skip(!!process.env.FM_SKIP_LIVE, "FM_SKIP_LIVE set (no API calls)");
  test.skip(!process.env.OPENAI_API_KEY && !existsSync("../.env"), "no API key configured (.env missing), so no live run");
  test.setTimeout(600_000);
  await page.goto("/");
  await page.getByRole("button", { name: "Run…" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("Find a case").fill("rv32_soc_bug_014");
  await dialog.getByRole("checkbox").first().check();
  await dialog.getByRole("button", { name: /^Start 1 run$/ }).click();
  await expect(page.getByRole("status")).toContainText("Started 1 live run");
  // the inbox shows it investigating, then ready to review once verified
  const item = page.getByRole("option").filter({ hasText: "rv32_soc_bug_014" }).first();
  await expect(item).toContainText(/Investigating now|Verified fix · ready to review/, { timeout: 60_000 });
  await expect(item).toContainText("Verified fix · ready to review", { timeout: 420_000 });
  await item.click();
  await page.getByRole("button", { name: "Open Investigation" }).click();
  await expect(page.getByTestId("replay-banner")).toHaveCount(0);
  await page.getByRole("navigation", { name: "Investigation path" }).getByRole("button", { name: /Divergence/ }).click();
  await page.getByRole("button", { name: "Open in Waveform" }).click();
  await expect(page.getByText(/First wrong value at \d+ · test checked at \d+/)).toBeVisible({ timeout: 120_000 });
  await expect(page.getByLabel("Following")).toContainText(/cycle \d+/);
  await expect(page.getByRole("region", { name: "Source" })).toContainText("rtl/");
  await page.keyboard.press("Control+Meta+f");                                     // leave the focus layout
  await page.goto(page.url().replace(/tab=waveform/, "tab=diff"));
  await expect(page.getByRole("table", { name: "Unified diff" })).toBeVisible();
  await expect(page.getByTestId("approve")).toBeEnabled();
  await page.getByTestId("approve").click();
  await expect(page.getByRole("status")).toContainText("Its fix is on flowmedic/fix-rv32_soc_bug_014", { timeout: 60_000 });
});

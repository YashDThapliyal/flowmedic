// Design review screenshots (13E): every screen and state, light and dark, 1440x900 and 1280x800.
//   node scripts/review-shots.mjs <outdir> [--live]   (--live starts one gpt-6-luna run for the running/review states)
import { chromium, request } from "@playwright/test";
import { readFileSync } from "node:fs";

const out = process.argv[2];
const live = process.argv.includes("--live");
const BASE = process.env.FM_URL || "http://127.0.0.1:8765";
const RUN = "rv32_soc_bug_014-20261124-074806-c1a2";
const sizes = [[1440, 900], [1280, 800]];
const demo = JSON.parse(readFileSync(new URL("../public/demo-script.json", import.meta.url))).steps;

const screens = [
  ["queue", "/?scope=all", '[data-testid="queue-row"]'],
  ["queue-empty", "/?scope=all&q=zzzz-no-match", "text=Nothing in this view"],
  ["case-replay", `/run/${RUN}`, '[data-testid="replay-banner"]'],
  ["case-waveform", `/run/${RUN}?tab=wave`, "text=Icarus Verilog 12 (4-state)"],
  ["case-graph", `/run/${RUN}?tab=graph`, ".react-flow__node"],
  ["case-diff", `/run/${RUN}?tab=diff`, '[data-testid="code-view"]'],
  ["case-log", `/run/${RUN}?tab=log`, "text=The full log"],
  ["compare", "/compare/rv32_soc_bug_014?model=gpt-6.2-sol", "text=What it saw"],
  ["results", "/results", "text=Cost against fix rate"],
  ["explorer", "/results#explorer-h", '[data-testid="explorer-cell"]'],
  ["showcase", "/showcase", "text=Failed chip runs, diagnosed."],
  ["system-map", `/system/${RUN}`, '[data-testid="system-map"]'],
  ["bins", "/bins", '[data-testid="bin-row"]'],
  ["audit", "/audit", "text=Data scope"],
  ["case-false-fix", "/run/alu_bug_401-20261124-073805-bd48", '[data-testid="false-fix"]'],
  ["case-panels-open", `/run/${RUN}`, '[data-testid="triage-panel"]', async (page) => {
    await page.getByTestId("consulted").locator("summary").click().catch(() => {});
    await page.getByTestId("triage-panel").locator("summary").click();
    await page.getByTestId("triage-panel").scrollIntoViewIfNeeded();
    await page.waitForTimeout(800);
  }],
];

const browser = await chromium.launch();
const api = await request.newContext({ baseURL: BASE });
const started = [];
for (const [w, h] of sizes) {
  for (const theme of ["light", "dark"]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: theme, reducedMotion: "reduce" });
    const page = await ctx.newPage();
    await page.addInitScript((t) => localStorage.setItem("fm.theme", t), theme);
    const shot = (name) => page.screenshot({ path: `${out}/${name}-${theme}-${w}x${h}.png` });
    for (const [name, path, sel, prep] of screens) {
      await page.goto(BASE + path);
      await page.waitForSelector(sel, { timeout: 90_000 });
      if (prep) await prep(page);
      if (name === "explorer") await page.getByRole("heading", { name: "Benchmark explorer" }).scrollIntoViewIfNeeded();
      await page.waitForTimeout(700);
      await shot(name);
    }
    // loading and error states: hold or fail the API
    await page.route("**/api/queue*", async (r) => { await new Promise((res) => setTimeout(res, 4000)); await r.continue().catch(() => {}); });
    await page.goto(`${BASE}/`); await page.waitForTimeout(600); await shot("queue-loading");
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await page.route("**/api/runs/**", (r) => r.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"server error (simulated for the review)"}' }));
    await page.goto(`${BASE}/run/${RUN}`); await page.waitForTimeout(800); await shot("case-error");
    await page.unroute("**/api/runs/**");
    if (live) {           // one live run per theme and size: the running state, then the review state
      const id = (await (await api.post("/api/live", { data: { case_id: "uart_tx_bug_012", model: "dev" } })).json()).run_id;
      started.push(id);
      await page.goto(`${BASE}/run/${id}`);
      await page.waitForSelector('[data-testid="pip-status"]');
      await page.waitForTimeout(2500);
      await shot("case-running");
      await page.waitForFunction(() => { const b = document.querySelector('[data-testid="approve"]'); return b && !b.disabled; }, null, { timeout: 180_000 });
      await page.waitForTimeout(500);
      await shot("case-review");
      await api.post(`/api/runs/${id}/review`, { data: { decision: "reject", note: "design review screenshots" } });
    }
    for (let i = 0; i < demo.length; i++) {
      await page.goto(`${BASE}/demo`);
      await page.waitForSelector('[data-testid="demo-bar"]');
      for (let k = 0; k < i; k++) await page.keyboard.press("ArrowRight");
      await page.waitForTimeout(i === 2 ? 2500 : 1500);
      await shot(`demo-${i + 1}`);
    }
    await ctx.close();
  }
}
await browser.close();
console.log("done", started.join(" "));

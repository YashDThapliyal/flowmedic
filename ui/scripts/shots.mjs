// Screenshot every screen for the design review: node scripts/shots.mjs <outdir> [width height]
import { chromium } from "@playwright/test";

const out = process.argv[2] || "shots";
const W = Number(process.argv[3] || 1440), H = Number(process.argv[4] || 900);
const BASE = process.env.FM_URL || "http://127.0.0.1:8765";
const RUN = process.env.FM_RUN || "rv32_soc_bug_014-20261124-074806-c1a2";

const browser = await chromium.launch();
for (const theme of ["light", "dark"]) {
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, colorScheme: theme, reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.addInitScript((t) => localStorage.setItem("fm.theme", t), theme);
  const shot = async (name) => page.screenshot({ path: `${out}/${name}-${theme}-${W}x${H}.png` });
  await page.goto(`${BASE}/?scope=all`); await page.waitForSelector('[data-testid="queue-row"]'); await shot("queue");
  await page.goto(`${BASE}/run/${RUN}`); await page.waitForSelector('[data-testid="replay-banner"]'); await page.waitForTimeout(600); await shot("case-replay");
  await page.getByRole("tab", { name: "Waveform" }).click(); await page.waitForTimeout(3500); await shot("case-waveform");
  await page.getByRole("tab", { name: "Diff" }).click(); await page.waitForTimeout(800); await shot("case-diff");
  await page.goto(`${BASE}/results`); await page.getByRole("heading", { name: "By tier", exact: true }).waitFor(); await shot("results");
  await ctx.close();
}
await browser.close();

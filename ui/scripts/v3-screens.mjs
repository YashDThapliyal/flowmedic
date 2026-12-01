// V3 screenshots for the README: real screens from the running server (recorded runs, read-only),
// 1440x900, into docs/screenshots/v3/. Run with the server up: `make screens`.
import { chromium } from "@playwright/test";
import { mkdirSync } from "node:fs";

const BASE = process.env.FM_URL || "http://127.0.0.1:8765";
const OUT = "../docs/screenshots/v3";
const DEMO = "rv32_soc_bug_014-20261124-074806-c1a2";
const ESCALATION = "fifo_bug_402-20261124-142856-956f";
mkdirSync(OUT, { recursive: true });

const shots = [
  { name: "01-review", path: "/", wait: '[aria-label="Investigation path"]' },
  { name: "02-investigation", path: `/run/${DEMO}?ev=2&sig=out_data&cyc=2496`, wait: '[aria-label="Evidence 2"]', layout: { queue: true } },
  { name: "03-waveform-source", path: `/run/${DEMO}?tab=waveform&ev=2&sig=out_data&cyc=2496`, wait: '[aria-label="Following"]', focus: true },
  { name: "04-repair-review", path: `/run/${DEMO}?tab=diff`, wait: '[aria-label="Unified diff"]', layout: { queue: false } },
  { name: "06-escalation", path: `/run/${ESCALATION}`, wait: '[aria-label="How to proceed"]', layout: { queue: true } },
  { name: "07-performance", path: "/performance", wait: '[aria-label="Evaluation explorer"]' },
  { name: "08-dark-replay", path: `/run/${DEMO}?ev=2&sig=out_data&cyc=2496`, wait: '[aria-label="Evidence 2"]', theme: "dark", layout: { queue: true } },
];

const browser = await chromium.launch();
for (const s of shots) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: s.theme || "light", reducedMotion: "reduce" });
  const layout = { sidebar: false, queue: true, inspector: true, ...(s.layout || {}) };
  await ctx.addInitScript((l) => { localStorage.setItem("fm.layout.case", JSON.stringify(l)); }, layout);
  const page = await ctx.newPage();
  await page.goto(`${BASE}${s.path}`);
  await page.waitForSelector(s.wait, { timeout: 60000 });
  if (s.focus) await page.keyboard.press("Control+Meta+f");
  await page.waitForTimeout(4000);
  await page.screenshot({ path: `${OUT}/${s.name}-${s.theme || "light"}.png` });
  await ctx.close();
  console.log(`${OUT}/${s.name}-${s.theme || "light"}.png`);
}
await browser.close();

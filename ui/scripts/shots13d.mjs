import { chromium } from "@playwright/test";
const out = process.argv[2];
const b = await chromium.launch();
for (const theme of ["light", "dark"]) {
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: theme, reducedMotion: "reduce" });
  const p = await ctx.newPage();
  await p.addInitScript((t) => localStorage.setItem("fm.theme", t), theme);
  await p.goto("http://127.0.0.1:8765/run/rv32_soc_bug_014-20261124-074806-c1a2?tab=graph");
  await p.waitForSelector(".react-flow__node", { timeout: 60000 }); await p.waitForTimeout(800);
  await p.screenshot({ path: `${out}/graph-${theme}.png` });
  await p.goto("http://127.0.0.1:8765/compare/rv32_soc_bug_014?model=gpt-6.2-sol"); await p.waitForTimeout(1500);
  await p.screenshot({ path: `${out}/compare-${theme}.png` });
  await p.goto("http://127.0.0.1:8765/results"); await p.getByRole("heading", { name: "Benchmark explorer" }).scrollIntoViewIfNeeded(); await p.waitForTimeout(800);
  await p.screenshot({ path: `${out}/explorer-${theme}.png` });
  await ctx.close();
}
await b.close();

// Screenshots for /showcase (13C), taken from replay mode so nothing runs: light and dark.
//   node scripts/showcase-shots.mjs   (server on 127.0.0.1:8765; writes ui/public/showcase/*.png)
import { chromium } from "@playwright/test";

const BASE = "http://127.0.0.1:8765";
const OUT = new URL("../public/showcase/", import.meta.url).pathname;
const HARD = "rv32_soc_bug_014-20261124-074806-c1a2";       // the rv32_soc demo replay
const ESCALATED = "pwm_bug_401-20261124-140018-0527";        // cheap agent, escalated correctly

const shots = [
  // [name, path, element to capture, wait-for selector]
  ["graph", `/run/${HARD}?tab=graph`, "main", ".react-flow__node"],
  ["escalation", `/run/${ESCALATED}`, "main", '[data-testid="pip-status"]'],
  ["gate", `/run/${HARD}?tab=wave`, "main", "text=Icarus Verilog 12 (4-state)"],
  ["results", "/results", 'section[aria-labelledby="pareto-h"]', "text=Cost against fix rate"],
];

const browser = await chromium.launch();
for (const theme of ["light", "dark"]) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: theme, reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.addInitScript((t) => { localStorage.setItem("fm.theme", t); localStorage.setItem("fm.avatar", "on"); }, theme);
  for (const [name, path, el, wait] of shots) {
    await page.goto(BASE + path);
    await page.waitForSelector(wait, { timeout: 90_000 });
    await page.waitForTimeout(1200);
    await page.locator(el).first().screenshot({ path: `${OUT}${name}-${theme}.png` });
  }
  await ctx.close();
}
await browser.close();
console.log("showcase screenshots written to", OUT);

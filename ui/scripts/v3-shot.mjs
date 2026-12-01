// Screenshot one route at 1440x900 for comparing with the V3 design PNGs.
// node scripts/v3-shot.mjs <path> <out.png> [light|dark] [waitSelector]
import { chromium } from "@playwright/test";
const [, , route = "/", out = "shot.png", theme = "light", wait = ""] = process.argv;
const b = await chromium.launch();
const p = await b.newPage({ viewport: { width: 1440, height: 900 }, colorScheme: theme, reducedMotion: "reduce" });
await p.goto(`http://127.0.0.1:8765${route}`);
if (wait) await p.waitForSelector(wait, { timeout: 20000 });
await p.waitForTimeout(1500);
await p.screenshot({ path: out });
await b.close();

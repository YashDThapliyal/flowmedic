// Renders the README banner (light and dark) to PNG at 2x, using the UI's Playwright install:
//   node docs/banner/render.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";

const dir = path.dirname(fileURLToPath(import.meta.url));
const { chromium } = createRequire(path.join(dir, "../../ui/package.json"))("@playwright/test");
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 320 }, deviceScaleFactor: 2 });
for (const theme of ["light", "dark"]) {
  await page.goto(`file://${path.join(dir, "banner.html")}?theme=${theme}`);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: path.join(dir, `banner-${theme}.png`) });
}
await browser.close();

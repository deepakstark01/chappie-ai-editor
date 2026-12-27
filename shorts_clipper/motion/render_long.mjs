import { rmSync } from "node:fs";
// Moments of a long video.  node render_long.mjs <job.json>   job: {assets, stills: bool, items: [{file, props}]}
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { enableTailwind } from "@remotion/tailwind-v4";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const serveUrl = await bundle({ entryPoint: path.join(here, "src", "edit", "index.tsx"), publicDir: job.assets, webpackOverride: enableTailwind, enableCaching: false });
// each bundle is a ~100-300 MB copy in Temp that nothing else removes (380 of them filled the C drive, 2026-12-26)
process.on("exit", () => { try { rmSync(serveUrl, { recursive: true, force: true }); } catch {} });
const chromiumOptions = { gl: process.env.REMOTION_GL || "angle" };
const browser = await openBrowser("chrome", { chromiumOptions });
const common = { serveUrl, puppeteerInstance: browser, chromiumOptions, logLevel: "error" };
for (const it of job.items) {
  try { // one broken moment must not stop the others
    const inputProps = it.props;
    const composition = await selectComposition({ ...common, id: it.id ?? "Long", inputProps });
    if (job.stills) {
      await renderStill({ ...common, composition, inputProps, output: it.file, frame: Math.floor(composition.durationInFrames * 0.78), imageFormat: "png", scale: 0.5 });
      console.log(`DONE ${it.file}`);
    } else {
      await renderMedia({ ...common, composition, inputProps, outputLocation: it.file, concurrency: "75%", muted: true, codec: "prores", proResProfile: "4444", pixelFormat: "yuva444p10le", imageFormat: "png" });
      console.log(`DONE ${it.file}`);
    }
  } catch (e) { console.log(`BROKEN ${it.file} ${String(e).slice(0, 200)}`); }
}
await browser.close({ silent: true });

import { rmSync } from "node:fs";
// Render Opus Motion Library motions (src/opus, vendored) as transparent clips. One bundle + one browser.
//
//   node render_opus.mjs <plan.json> <out-prefix>
// plan.json: {"width":1080,"height":1920,"items":[{"id":"comic-burst","start":3.2,"frames":60,"props":{...}}]}
// Prints JSON to stdout: [{"file": "<out-prefix>_0.mov", "start": 3.2}, ...]
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, selectComposition } from "@remotion/renderer";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const [planPath, outPrefix] = process.argv.slice(2);
if (!planPath || !outPrefix) {
  console.error("usage: node render_opus.mjs <plan.json> <out-prefix>");
  process.exit(2);
}
const plan = JSON.parse(fs.readFileSync(planPath, "utf8"));
if (!plan.items?.length) {
  process.stdout.write("[]\n");
  process.exit(0);
}

const serveUrl = await bundle({ entryPoint: path.join(here, "src", "index.ts"), publicDir: path.join(here, "..", "assets") });
// each bundle is a ~100-300 MB copy in Temp that nothing else removes (380 of them filled the C drive, 2026-12-26)
process.on("exit", () => { try { rmSync(serveUrl, { recursive: true, force: true }); } catch {} });
const chromiumOptions = { gl: process.env.REMOTION_GL || "angle" };
const browser = await openBrowser("chrome", {
  ...(process.env.REMOTION_BROWSER ? { browserExecutable: process.env.REMOTION_BROWSER } : {}),
  chromiumOptions,
});
try {
  const out = [];
  for (const [i, it] of plan.items.entries()) {
    const inputProps = { id: it.id, props: it.props || {}, frames: it.frames, width: plan.width, height: plan.height, shiftY: it.shiftY || 0, scale: it.scale || 1 };
    const composition = await selectComposition({ serveUrl, id: "Opus", inputProps, puppeteerInstance: browser });
    const file = `${outPrefix}_${i}.mov`;
    await renderMedia({
      composition,
      serveUrl,
      inputProps,
      codec: "prores",
      proResProfile: "4444",
      pixelFormat: "yuva444p10le",
      imageFormat: "png",
      outputLocation: file,
      puppeteerInstance: browser,
      chromiumOptions,
      concurrency: "100%",
      logLevel: "error",
    });
    out.push({ file, start: it.start });
  }
  process.stdout.write(JSON.stringify(out) + "\n");
} finally {
  await browser.close({ silent: true });
}

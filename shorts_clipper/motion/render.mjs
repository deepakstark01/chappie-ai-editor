import { rmSync } from "node:fs";
// Render only the stretches of the overlay where an effect is on screen (most of a short has none).
// One bundle + one browser for all stretches. Each stretch → transparent ProRes 4444 .mov.
//
//   node render.mjs <props.json> <out-prefix>
// Prints JSON to stdout: [{"file": "<out-prefix>_0.mov", "start": 1.23}, ...]  (start in seconds)
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, selectComposition } from "@remotion/renderer";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const timing = JSON.parse(fs.readFileSync(path.join(here, "src", "timing.json"), "utf8"));
const [propsPath, outPrefix] = process.argv.slice(2);
if (!propsPath || !outPrefix) {
  console.error("usage: node render.mjs <props.json> <out-prefix>");
  process.exit(2);
}
const props = JSON.parse(fs.readFileSync(propsPath, "utf8"));
const fps = props.fps;
const last = Math.max(0, Math.round(props.duration * fps) - 1);

// Seconds each effect is visible → merged frame ranges (padded a little).
const windows = [
  ...props.keywords.map((k) => [k.t, k.t + timing.keywordHold]),
  ...props.emojis.map((e) => [e.t, e.t + timing.emojiBurst]),
  ...props.cuts.map((c) => [c - timing.cutLead, c - timing.cutLead + timing.cutLen]),
  ...props.hits.map((h) => [h, h + timing.shockLen]),
  ...(props.marks || []).map((m) => [m.t, m.t + 1.3]),
  ...(props.cards || []).map((c) => [c.t, c.t + c.d]),
  ...(props.fx || []).map((c) => [c.t, c.t + c.d]),
  ...(props.stickers || []).map((c) => [c.t, c.t + c.d]),
  ...(props.endCard
    ? props.endCardAt != null
      ? [[props.endCardAt, props.endCardAt + (props.endCardLen || timing.endCard)]]
      : [[props.duration - timing.endCard, props.duration]]
    : []),
]
  .map(([a, b]) => [Math.max(0, Math.floor(a * fps) - 2), Math.min(last, Math.ceil(b * fps) + 2)])
  .filter(([a, b]) => b > a)
  .sort((x, y) => x[0] - y[0]);
const ranges = [];
for (const [a, b] of windows) {
  const prev = ranges[ranges.length - 1];
  if (prev && a <= prev[1] + Math.round(0.3 * fps)) prev[1] = Math.max(prev[1], b);
  else ranges.push([a, b]);
}
if (!ranges.length) {
  process.stdout.write("[]\n");
  process.exit(0);
}

const serveUrl = await bundle({ entryPoint: path.join(here, "src", "index.ts"), publicDir: path.join(here, "..", "assets") });
// each bundle is a ~100-300 MB copy in Temp that nothing else removes (380 of them filled the C drive, 2026-12-26)
process.on("exit", () => { try { rmSync(serveUrl, { recursive: true, force: true }); } catch {} });
// gl "angle": Chrome draws with the GPU (D3D11 on Windows) instead of the software rasteriser.
const chromiumOptions = { gl: process.env.REMOTION_GL || "angle" };
const browser = await openBrowser("chrome", {
  ...(process.env.REMOTION_BROWSER ? { browserExecutable: process.env.REMOTION_BROWSER } : {}),
  chromiumOptions,
});
try {
  const composition = await selectComposition({ serveUrl, id: "Overlay", inputProps: props, puppeteerInstance: browser });
  const out = [];
  for (const [i, [a, b]] of ranges.entries()) {
    const file = `${outPrefix}_${i}.mov`;
    await renderMedia({
      composition,
      serveUrl,
      inputProps: props,
      codec: "prores",
      proResProfile: "4444",
      pixelFormat: "yuva444p10le",
      imageFormat: "png",
      frameRange: [a, b],
      outputLocation: file,
      puppeteerInstance: browser,
      chromiumOptions,
      concurrency: "100%",
      logLevel: "error",
    });
    out.push({ file, start: a / fps });
  }
  process.stdout.write(JSON.stringify(out) + "\n");
} finally {
  await browser.close({ silent: true });
}

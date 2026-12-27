import { rmSync } from "node:fs";
// Captions and scenes of a "Video edit" (src/edit, Tailwind).
//   node render_edit.mjs <job.json>
// job: {props, parts: [{file, layer, y, h, from, to, opaque}], stills: [{file, layer, frame, props?}]}  (frames, inclusive)
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { enableTailwind } from "@remotion/tailwind-v4";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const serveUrl = await bundle({ entryPoint: path.join(here, "src", "edit", "index.tsx"), publicDir: job.assets || null, webpackOverride: enableTailwind, enableCaching: false }); // the classes of a video are only in its own files
// each bundle is a ~100-300 MB copy in Temp that nothing else removes (380 of them filled the C drive, 2026-12-26)
process.on("exit", () => { try { rmSync(serveUrl, { recursive: true, force: true }); } catch {} });
const chromiumOptions = { gl: process.env.REMOTION_GL || "angle" };
const browser = await openBrowser("chrome", {
  ...(process.env.REMOTION_BROWSER ? { browserExecutable: process.env.REMOTION_BROWSER } : {}),
  chromiumOptions,
});
const checks = {}; // the last word of every page about itself (Html.tsx)
const common = { serveUrl, puppeteerInstance: browser, chromiumOptions, logLevel: "error" };
try {
  for (const s of job.stills || []) {
    const inputProps = { ...job.props, ...(s.props || {}), layer: s.layer, regionY: 0, regionH: job.props.height };
    const composition = await selectComposition({ ...common, id: "Edit", inputProps });
    await renderStill({ ...common, composition, inputProps, output: s.file, frame: s.frame, imageFormat: "png", scale: job.scale || 1, onBrowserLog: (l) => { if (l.text.startsWith("CHECK ")) checks[l.text.split(" ")[1]] = l.text; } });
  }
  for (const c of Object.values(checks)) console.error(c);
  for (const p of job.parts || []) {
    const t0 = Date.now();
    const inputProps = { ...job.props, layer: p.layer, regionY: p.y, regionH: p.h };
    const composition = await selectComposition({ ...common, id: "Edit", inputProps });
    await renderMedia({ ...common, composition, inputProps, frameRange: [p.from, p.to], outputLocation: p.file, concurrency: "75%", muted: true,
      ...(p.opaque ? { codec: "h264", crf: 12, imageFormat: "jpeg", jpegQuality: 95 } : { codec: "prores", proResProfile: "4444", pixelFormat: "yuva444p10le", imageFormat: "png" }) });
    console.error(`${p.layer} ${p.from}-${p.to}: ${((Date.now() - t0) / 1000).toFixed(1)}s`);
  }
  process.stdout.write("ok\n");
} finally {
  await browser.close({ silent: true });
}

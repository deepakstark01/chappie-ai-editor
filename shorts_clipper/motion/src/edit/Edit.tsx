import React, { useEffect, useState } from "react";
import { AbsoluteFill, continueRender, delayRender, Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import "./style.css";
import "./fonts";
import { Behind, SceneView } from "./Scenes";
import { Free } from "./Free";
import { Html, useFonts } from "./Html";
import { Six, type SixStyle } from "./Six";
import { Stack } from "./Text";
import type { Block, EditProps, Look, Scene } from "./types";

const Caption: React.FC<{ b: Block; look: Look; y: number; i: number }> = ({ b, look, y, i }) => {
  const now = useCurrentFrame() / useVideoConfig().fps;
  const o = interpolate(now, [b.t + b.d - 0.1, b.t + b.d], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <div className="absolute inset-x-0 flex justify-center" style={{ top: y, translate: "0 -50%", opacity: o }}>
      <Stack words={b.words} look={{ ...look, ratio: Math.max(look.ratio, 0.52) }} size={128} max={860} on="video" align={i % 2 ? 1 : -1} />
    </div>
  );
};

const SixBlock: React.FC<{ b: Block; y: number; now: number }> = ({ b, y, now }) => (
  <div className="absolute inset-x-0 flex items-center justify-center" style={{ top: y - 225 + (b.dy ?? 0), height: 450, opacity: interpolate(now, [b.t + b.d - 0.06, b.t + b.d], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) }}>
    <Six style={b.six as SixStyle} words={b.words.map((w) => ({ text: w.text, t: w.t, strong: w.key }))} now={now} n={b.n ?? 0} width={930} accent={b.accent} lead={0.05} />
  </div>
);

/** A moment designed by the model. "full" arrives and leaves like a camera move, "over" fades, "cutout" stands behind the speaker. */
const Moment: React.FC<{ s: Scene; check?: string }> = ({ s, check }) => {
  const now = useCurrentFrame() / useVideoConfig().fps - s.t;
  const c = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
  const inn = interpolate(now, [0, 0.26], [0, 1], { ...c, easing: Easing.bezier(0.16, 1, 0.3, 1) });
  const end = interpolate(now, [s.d - 0.2, s.d], [0, 1], { ...c, easing: Easing.in(Easing.quad) });
  const push = 1 + 0.05 * Math.max(0, now / s.d);
  const st: React.CSSProperties = s.mode === "cutout" ? { transform: `scale(${push})`, transformOrigin: "50% 20%" }
    : { transform: `scale(${push * (s.mode === "full" ? 1.22 - 0.22 * inn + end * 0.2 : 1)})`, opacity: Math.min(1, inn * 2.4) * (1 - end), filter: inn < 0.97 || end > 0.03 ? `blur(${(1 - inn) * 18 + end * 16}px)` : undefined };
  if (s.mode === "split") { // the panel comes down while the speaker moves down with it (video_edit.py uses the same curve)
    const ease = (x: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
    const e = Math.min(ease(now / 0.35), ease((s.d - now) / 0.35));
    return (
      <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: s.h! * 3, overflow: "hidden", transform: `translateY(${(e - 1) * 102}%)`, boxShadow: "0 10px 40px rgba(0,0,0,.55)" }}>
        <Html root={s.page!} t0={s.t} h={s.h} check={check} />
      </div>);
  }
  return <AbsoluteFill style={st}><Html root={s.page!} t0={s.t} check={check} floor={s.floor} /></AbsoluteFill>;
};

export const Edit: React.FC<EditProps> = (p) => {
  const now = useCurrentFrame() / p.fps;
  const [handle] = useState(() => delayRender("fonts"));
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const want = [p.look.big, p.look.small, { family: "Anton", weight: 400, italic: false }].map((f) => document.fonts.load(`${f.italic ? "italic " : ""}${f.weight} 60px "${f.family}"`));
    Promise.all(want).then(() => { setReady(true); continueRender(handle); });
  }, [handle, p.look]);
  const fonts = useFonts();
  if (!ready || !fonts) return null;
  const on = (x: { t: number; d: number }) => now >= x.t - 1e-3 && now < x.t + x.d;
  return (
    <div className="absolute left-0" style={{ top: -p.regionY, width: p.width, height: p.height }}>
      <AbsoluteFill>
        {p.layer === "captions" && p.shade?.some(on) && <div className="absolute inset-x-0" style={{ top: p.captionY - 225, height: 450, background: "radial-gradient(60% 50% at 50% 50%, rgba(0,0,0,.78), transparent)" }} />}
        {p.layer === "captions" && p.blocks.map((b, i) => (!on(b) ? null : b.six ? <SixBlock key={i} b={b} y={p.captionY} now={now} /> : b.tree ? <div key={i} className="absolute left-0" style={{ top: p.captionY - 225 + (b.dy ?? 0), opacity: interpolate(now, [b.t + b.d - 0.1, b.t + b.d], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) }}><Html root={b.tree} t0={0} h={150} /></div> : <Caption key={i} b={b} look={p.look} y={p.captionY} i={i} />))}
        {p.layer === "scene" && p.scenes.map((s, i) => (s.type !== "behind" && on(s) ? (s.page ? (s.mode === "cutout" ? null : <Moment key={i} s={s} check={p.check ? `${i}` : undefined} />) : s.type === "free" ? <Free key={i} s={s} look={p.look} part="front" /> : <SceneView key={i} s={s} look={p.look} />) : null))}
        {p.layer === "behind" && p.scenes.map((s, i) => (!on(s) ? null : s.page ? (s.mode === "cutout" ? <Moment key={i} s={s} check={p.check ? `${i}` : undefined} /> : null) : s.type === "free" ? <Free key={i} s={s} look={p.look} part="back" /> : s.type === "behind" ? <Behind key={i} s={s} look={p.look} /> : null))}
      </AbsoluteFill>
    </div>
  );
};

// Fun layer: screen effects and stickers (FUN_FX=on). Everything is drawn from the frame number only, so the
// render is exact frame by frame (no CSS transitions / timers).
import React, { useEffect, useState } from "react";
import {
  AbsoluteFill,
  continueRender,
  delayRender,
  interpolate,
  random,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Lottie, LottieAnimationData } from "@remotion/lottie";
import { Gif } from "@remotion/gif";
import { FunFx, Sticker } from "./types";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

const useLocal = (t: number, d: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = frame - Math.round(t * fps);
  const total = Math.max(1, Math.round(d * fps));
  return { f, total, fps, on: f >= 0 && f <= total };
};

type Box = { top: number; height: number; width: number };

// ---------------------------------------------------------------------------
// Impact: manga focus lines rush in from the edges around the action, with a 2-frame white flash.
// ---------------------------------------------------------------------------
const Impact: React.FC<{ fx: FunFx; box: Box; seed: number }> = ({ fx, box, seed }) => {
  const { f, total, fps, on } = useLocal(fx.t, fx.d);
  if (!on) return null;
  const cx = box.width / 2;
  const cy = box.top + box.height * 0.45;
  const reach = Math.hypot(box.width, box.height) * 0.7;
  const fade = interpolate(f, [total * 0.55, total], [1, 0], clamp);
  const flash = interpolate(f, [0, 1, 3], [0.85, 0.6, 0], clamp);
  const lines = Array.from({ length: 64 }, (_, i) => {
    const r = (n: number) => random(`imp-${seed}-${i}-${n}-${Math.floor(f / 2)}`); // re-rolls every 2 frames
    const a = (i / 64) * Math.PI * 2 + r(0) * 0.08;
    const inner = reach * (0.2 + r(1) * 0.2);
    const w = 6 + r(2) * 18;
    const x1 = cx + Math.cos(a) * inner;
    const y1 = cy + Math.sin(a) * inner;
    const x2 = cx + Math.cos(a) * reach;
    const y2 = cy + Math.sin(a) * reach;
    return <polygon key={i} points={`${x1},${y1} ${x2 + Math.sin(a) * w},${y2 - Math.cos(a) * w} ${x2 - Math.sin(a) * w},${y2 + Math.cos(a) * w}`}
      fill={i % 5 === 0 ? "rgba(255,229,0,0.9)" : "rgba(255,255,255,0.95)"} />;
  });
  return (
    <div style={{ position: "absolute", left: 0, top: box.top, width: box.width, height: box.height, overflow: "hidden" }}>
      <svg width={box.width} height={box.height} viewBox={`0 ${box.top} ${box.width} ${box.height}`}
        style={{ position: "absolute", inset: 0, opacity: fade }}>
        {lines}
      </svg>
      <div style={{ position: "absolute", inset: 0, background: "#fff", opacity: flash }} />
      <div style={{ position: "absolute", inset: 0, opacity: fade * 0.5,
        background: `radial-gradient(circle at 50% 45%, rgba(0,0,0,0) 30%, rgba(0,0,0,0.75) 100%)` }} />
    </div>
  );
};

// ---------------------------------------------------------------------------
// Glitch: RGB-split slices and noise blocks that jump every frame, strongest at the start.
// ---------------------------------------------------------------------------
const Glitch: React.FC<{ fx: FunFx; box: Box; seed: number }> = ({ fx, box, seed }) => {
  const { f, total, on } = useLocal(fx.t, fx.d);
  if (!on) return null;
  const power = interpolate(f, [0, total * 0.3, total], [1, 0.8, 0], clamp);
  const bars = Array.from({ length: 14 }, (_, i) => {
    const r = (n: number) => random(`gl-${seed}-${i}-${n}-${f}`);
    if (r(0) > 0.35 + power * 0.5) return null;
    const y = box.top + r(1) * box.height;
    const h = 6 + r(2) * 70 * power;
    const shift = (r(3) - 0.5) * 120 * power;
    const colors = ["rgba(255,0,60,0.55)", "rgba(0,255,240,0.55)", "rgba(255,255,255,0.35)", "rgba(0,0,0,0.6)"];
    return <div key={i} style={{ position: "absolute", left: shift, top: y, width: box.width, height: h,
      background: colors[Math.floor(r(4) * colors.length)], mixBlendMode: "screen" }} />;
  });
  const blocks = Array.from({ length: 10 }, (_, i) => {
    const r = (n: number) => random(`gb-${seed}-${i}-${n}-${Math.floor(f / 2)}`);
    if (r(0) > power) return null;
    return <div key={i} style={{ position: "absolute", left: r(1) * box.width, top: box.top + r(2) * box.height,
      width: 30 + r(3) * 180, height: 10 + r(4) * 40,
      background: r(5) > 0.5 ? "rgba(255,0,180,0.7)" : "rgba(0,255,120,0.6)" }} />;
  });
  return (
    <div style={{ position: "absolute", left: 0, top: 0, width: box.width, height: box.top + box.height, overflow: "hidden" }}>
      {bars}
      {blocks}
      <div style={{ position: "absolute", left: 0, top: box.top, width: box.width, height: box.height, opacity: 0.25 * power,
        backgroundImage: "repeating-linear-gradient(0deg, rgba(0,0,0,0.8) 0px, rgba(0,0,0,0.8) 2px, transparent 2px, transparent 5px)" }} />
    </div>
  );
};

// ---------------------------------------------------------------------------
// VHS: scanlines, a rolling tracking band, chroma tint and the REWIND label.
// ---------------------------------------------------------------------------
const Vhs: React.FC<{ fx: FunFx; box: Box; seed: number }> = ({ fx, box, seed }) => {
  const { f, total, fps, on } = useLocal(fx.t, fx.d);
  if (!on) return null;
  const io = Math.min(interpolate(f, [0, 4], [0, 1], clamp), interpolate(f, [total - 5, total], [1, 0], clamp));
  const band = ((f * 23) % (box.height + 200)) - 100;
  const blink = Math.floor(f / (fps * 0.4)) % 2 === 0;
  const jitter = (random(`vhs-${seed}-${f}`) - 0.5) * 6;
  return (
    <div style={{ position: "absolute", left: 0, top: box.top, width: box.width, height: box.height, overflow: "hidden", opacity: io }}>
      <div style={{ position: "absolute", inset: 0, background: "linear-gradient(180deg, rgba(40,0,80,0.18), rgba(0,40,60,0.22))" }} />
      <div style={{ position: "absolute", inset: 0,
        backgroundImage: "repeating-linear-gradient(0deg, rgba(0,0,0,0.35) 0px, rgba(0,0,0,0.35) 2px, transparent 2px, transparent 4px)" }} />
      <div style={{ position: "absolute", left: jitter, top: band, width: box.width, height: 46,
        background: "linear-gradient(180deg, rgba(255,255,255,0), rgba(255,255,255,0.28), rgba(255,255,255,0))" }} />
      <div style={{ position: "absolute", left: 44 + jitter, top: 38, fontFamily: "Montserrat", fontWeight: 800, fontSize: 64,
        color: "#fff", letterSpacing: 4, textShadow: "3px 0 rgba(255,0,60,0.8), -3px 0 rgba(0,255,240,0.8)" }}>
        {blink ? "◀◀ REWIND" : "◀◀"}
      </div>
      <div style={{ position: "absolute", right: 44, bottom: 40, fontFamily: "Montserrat", fontWeight: 800, fontSize: 40,
        color: "#fff", opacity: 0.85, textShadow: "2px 0 rgba(255,0,60,0.8), -2px 0 rgba(0,255,240,0.8)" }}>
        SP 0:00:{String(Math.floor(f / fps) + 12).padStart(2, "0")}
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// Light leak: soft warm blobs drift across the frame (screen blend), fade in and out.
// ---------------------------------------------------------------------------
const LightLeak: React.FC<{ fx: FunFx; box: Box }> = ({ fx, box }) => {
  const { f, total, on } = useLocal(fx.t, fx.d);
  if (!on) return null;
  const p = f / total;
  const a = Math.sin(Math.PI * Math.min(1, p)) * 0.9;
  const x = interpolate(p, [0, 1], [-0.3, 1.1]) * box.width;
  return (
    <div style={{ position: "absolute", left: 0, top: 0, width: box.width, height: box.top + box.height, overflow: "hidden",
      mixBlendMode: "screen", opacity: a }}>
      <div style={{ position: "absolute", left: x - 600, top: box.top - 250, width: 1200, height: 1300, borderRadius: "50%",
        background: "radial-gradient(closest-side, rgba(255,140,40,1), rgba(255,50,110,0.6) 55%, rgba(255,50,110,0))" }} />
      <div style={{ position: "absolute", left: box.width - x - 350, top: box.top + box.height * 0.4, width: 850, height: 900,
        borderRadius: "50%", background: "radial-gradient(closest-side, rgba(255,215,110,0.95), rgba(255,215,110,0))" }} />
    </div>
  );
};

// ---------------------------------------------------------------------------
// Speed lines: thin streaks racing in from the sides of the gameplay band.
// ---------------------------------------------------------------------------
const SpeedLines: React.FC<{ fx: FunFx; box: Box; seed: number }> = ({ fx, box, seed }) => {
  const { f, total, on } = useLocal(fx.t, fx.d);
  if (!on) return null;
  const io = Math.min(interpolate(f, [0, 4], [0, 1], clamp), interpolate(f, [total - 6, total], [1, 0], clamp));
  const lines = Array.from({ length: 34 }, (_, i) => {
    const r = (n: number) => random(`sp-${seed}-${i}-${n}`);
    const left = i % 2 === 0;
    const y = box.top + r(0) * box.height;
    const len = 160 + r(1) * 420;
    const speed = 50 + r(2) * 60;
    const travel = ((f * speed + r(3) * 2000) % (box.width * 0.55 + len)) - len;
    const x = left ? travel : box.width - travel - len;
    return <div key={i} style={{ position: "absolute", left: x, top: y, width: len, height: 2 + r(4) * 5,
      borderRadius: 4, opacity: 0.5 + r(5) * 0.5,
      background: left ? "linear-gradient(90deg, rgba(255,255,255,0), #fff)" : "linear-gradient(90deg, #fff, rgba(255,255,255,0))" }} />;
  });
  return (
    <div style={{ position: "absolute", left: 0, top: box.top, width: box.width, height: box.height, overflow: "hidden", opacity: io }}>
      <div style={{ position: "absolute", left: 0, top: -box.top }}>{lines}</div>
      <div style={{ position: "absolute", inset: 0,
        background: "linear-gradient(90deg, rgba(0,0,0,0.45), rgba(0,0,0,0) 22%, rgba(0,0,0,0) 78%, rgba(0,0,0,0.45))" }} />
    </div>
  );
};

// ---------------------------------------------------------------------------
// Stickers: animated Noto emoji (Lottie) or a GIPHY reaction GIF, as a die-cut sticker that slaps on.
// ---------------------------------------------------------------------------
const useLottie = (src: string) => {
  const [data, setData] = useState<LottieAnimationData | null>(null);
  const [handle] = useState(() => delayRender(`lottie ${src}`));
  useEffect(() => {
    fetch(staticFile(src))
      .then((r) => r.json())
      .then((j) => setData(j))
      .catch(() => setData(null))
      .finally(() => continueRender(handle));
  }, [src, handle]);
  return data;
};

const LottieSticker: React.FC<{ s: Sticker; size: number }> = ({ s, size }) => {
  const data = useLottie(s.src);
  if (!data) return null;
  return <Lottie animationData={data} loop style={{ width: size, height: size }} />;
};

const StickerView: React.FC<{ s: Sticker; box: Box; index: number }> = ({ s, box, index }) => {
  const { f, total, fps, on } = useLocal(s.t, s.d);
  const isGif = s.kind === "gif";
  // place picked by the engine (fun_pass._spot: clear of captions, keywords, emoji bursts, cards);
  // older props without it: beside the action, above the captions
  const size = s.size ?? (isGif ? 380 : 280);
  const right = s.x !== undefined ? s.x > box.width / 2 - size / 2 : index % 2 === 0;
  const x = s.x ?? (right ? box.width - size - 50 : 50);
  const y = s.y ?? box.top + box.height * 0.3;
  const slap = spring({ frame: Math.max(0, f), fps, config: { damping: 10, stiffness: 260, mass: 0.6 } });
  const out = interpolate(f, [total - 0.2 * fps, total], [1, 0], clamp);
  const tilt = (right ? 7 : -7) + Math.sin(f / fps * 5) * 2;
  const scale = interpolate(slap, [0, 1], [1.8, 1]) * interpolate(out, [0, 1], [0.6, 1]);
  const gh = Math.round((size * (s.h || 1)) / (s.w || 1));
  const body = isGif && s.cut ? (
    // GIPHY sticker: already a cut-out, so no frame; a white glow + shadow like a die-cut sticker
    <div style={{ filter: "drop-shadow(0 0 6px #fff) drop-shadow(0 12px 18px rgba(0,0,0,0.5))" }}>
      <Gif src={staticFile(s.src)} width={size} height={gh} fit="contain" />
    </div>
  ) : isGif ? (
    <div style={{ background: "#fff", padding: 10, borderRadius: 26, boxShadow: "0 14px 30px rgba(0,0,0,0.45)" }}>
      <div style={{ width: size, height: Math.round((size * (s.h || 1)) / (s.w || 1)), borderRadius: 18, overflow: "hidden" }}>
        <Gif src={staticFile(s.src)} width={size} height={Math.round((size * (s.h || 1)) / (s.w || 1))} fit="cover" />
      </div>
    </div>
  ) : (
    <div style={{ filter: "drop-shadow(0 0 0 #fff) drop-shadow(0 12px 18px rgba(0,0,0,0.5))" }}>
      <LottieSticker s={s} size={size} />
    </div>
  );
  // keep the sticker mounted (Lottie / GIF loading) but invisible outside its time
  return (
    <div style={{ position: "absolute", left: x, top: y, opacity: on ? out * Math.min(1, slap * 3) : 0,
      transform: `scale(${on ? scale : 0.01}) rotate(${tilt}deg)`, transformOrigin: "center" }}>
      {body}
    </div>
  );
};

export const FunLayer: React.FC<{ fx: FunFx[]; stickers: Sticker[]; top: number; height: number }> = ({
  fx, stickers, top, height,
}) => {
  const { width } = useVideoConfig();
  const box = { top, height, width };
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {fx.map((e, i) => {
        if (e.fx === "impact") return <Impact key={`f${i}`} fx={e} box={box} seed={i} />;
        if (e.fx === "glitch") return <Glitch key={`f${i}`} fx={e} box={box} seed={i} />;
        if (e.fx === "vhs") return <Vhs key={`f${i}`} fx={e} box={box} seed={i} />;
        if (e.fx === "light-leak") return <LightLeak key={`f${i}`} fx={e} box={box} />;
        if (e.fx === "speed-lines") return <SpeedLines key={`f${i}`} fx={e} box={box} seed={i} />;
        return null;
      })}
      {stickers.map((s, i) => <StickerView key={`s${i}`} s={s} box={box} index={i} />)}
    </AbsoluteFill>
  );
};

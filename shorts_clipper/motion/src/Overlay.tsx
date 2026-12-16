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
import timing from "./timing.json";
import styles from "./styles.json";
import {
  CutVariant,
  EmojiBurst,
  EmojiVariant,
  EndVariant,
  Keyword,
  KeywordVariant,
  OverlayProps,
  ShockVariant,
} from "./types";
import { CardsLayer, SubscribeEnd } from "./Cards";
import { FunLayer } from "./Fun";

const EMOJI_FONT = '"Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", sans-serif';
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** Load the engine's own fonts (assets/fonts) before the first frame is captured. */
const useFonts = () => {
  const [handle] = useState(() => delayRender("fonts"));
  useEffect(() => {
    const faces = [
      new FontFace("Anton", `url(${staticFile("fonts/Anton-Regular.ttf")})`),
      new FontFace("Montserrat", `url(${staticFile("fonts/Montserrat-ExtraBold.ttf")})`, { weight: "800" }),
      new FontFace("Inter", `url(${staticFile("fonts/Inter.ttf")})`, { weight: "100 900" }),
    ];
    Promise.all(faces.map((f) => f.load()))
      .then((loaded) => loaded.forEach((f) => document.fonts.add(f)))
      .finally(() => continueRender(handle));
  }, [handle]);
};

/** Frames since `t` seconds (negative before it). */
const useSince = (t: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return frame - Math.round(t * fps);
};

// Every effect comes in several styles (styles.json; motion.py picks one per item so shorts and items differ).
// A prop without a variant draws the original look.
type Pal = { fill: string; stroke: string; accent: string };
const PALETTES = styles.palettes as Record<string, Pal>;
const pick = <T extends string>(v: string | undefined, list: string[], dflt: T): T =>
  (v && list.includes(v) ? v : dflt) as T;
const easeOut3 = (x: number) => 1 - Math.pow(1 - x, 3);
const easeIn2 = (x: number) => x * x;

// ---------------------------------------------------------------------------
// Keyword pop: big outlined word, 7 entrance styles, holds, then snaps out.
// ---------------------------------------------------------------------------
const KEYWORD_HOLD = timing.keywordHold; // seconds on screen

const wordStyle = (size: number, fill: string, stroke: string): React.CSSProperties => ({
  fontFamily: "Anton",
  fontSize: size,
  lineHeight: 1,
  letterSpacing: 2,
  color: fill,
  WebkitTextStroke: `${Math.round(size * 0.11)}px ${stroke}`,
  paintOrder: "stroke fill",
  textShadow: `0 10px 0 ${stroke}, 0 14px 30px rgba(0,0,0,0.55)`,
  whiteSpace: "nowrap",
});

const KeywordPop: React.FC<{ k: Keyword; y: number; index: number }> = ({ k, y, index }) => {
  const { fps, width } = useVideoConfig();
  const f = useSince(k.t);
  const total = Math.round(KEYWORD_HOLD * fps);
  if (f < 0 || f > total) return null;

  const variant = pick<KeywordVariant>(k.variant, styles.keyword, "spring");
  const pal: Pal = PALETTES[k.palette || "yellow"] || PALETTES.yellow;
  const fill = k.color || pal.fill;
  const stroke = pal.stroke;
  const accent = k.color && pal.accent.toUpperCase() === k.color.toUpperCase() ? "#FFFFFF" : pal.accent;
  const size = Math.min(160, Math.floor((width * 0.86) / Math.max(4, k.text.length * 0.55)));
  const textW = k.text.length * 0.55 * size;
  const out = interpolate(f, [total - 0.14 * fps, total], [1, 0], clamp);
  const sec = f / fps;
  const row = (children: React.ReactNode, extra?: React.CSSProperties) => (
    <div style={{ position: "absolute", left: 0, right: 0, top: y, display: "flex", justifyContent: "center", ...extra }}>
      {children}
    </div>
  );

  if (variant === "slam") {
    // drops from huge onto the screen, shakes on impact, dust lines fly out
    const land = 0.12 * fps;
    const p = Math.min(1, f / land);
    const scale = f < land ? 2.8 - 1.8 * easeIn2(p) : 1 + 0.06 * Math.exp(-(f - land) / 4) * Math.cos((f - land) / 2);
    const shakeAmp = f >= land ? 16 * Math.exp(-(f - land) / (0.12 * fps)) : 0;
    const sx = (random(`sl-${index}-${f}-x`) - 0.5) * 2 * shakeAmp;
    const sy = (random(`sl-${index}-${f}-y`) - 0.5) * 2 * shakeAmp;
    const d = Math.max(0, f - land) / (0.3 * fps);
    const lines = d > 0 && d < 1 ? Array.from({ length: 12 }, (_, i) => {
      const a = (i / 12) * Math.PI * 2 + 0.2;
      const r0 = 0.5 + d * 0.5;
      const cx = Math.cos(a) * (textW / 2 + 20) * r0;
      const cy = Math.sin(a) * (size * 0.7) * r0;
      return <div key={i} style={{ position: "absolute", left: "50%", top: size / 2, width: 44 * (1 - d) + 8, height: 8,
        borderRadius: 4, background: i % 3 === 0 ? accent : "#fff", opacity: 1 - d,
        transform: `translate(${cx}px, ${cy}px) rotate(${(a * 180) / Math.PI}deg)` }} />;
    }) : null;
    return row(<>
      {lines}
      <div style={{ ...wordStyle(size, fill, stroke), transform: `translate(${sx}px, ${sy}px) scale(${scale * (0.85 + 0.15 * out)})`,
        opacity: Math.min(1, f / 3) * out }}>{k.text}</div>
    </>);
  }

  if (variant === "type") {
    // letters pop in one by one (typewriter), a caret blinks at the end
    const chars = Array.from(k.text);
    const step = Math.min(0.05, 0.55 / Math.max(1, chars.length)) * fps;
    const typed = Math.min(chars.length, Math.floor(f / step) + 1);
    return row(
      <div style={{ display: "flex", alignItems: "flex-end", opacity: out, transform: `translateY(${(1 - out) * -30}px)` }}>
        {chars.map((ch, i) => {
          const g = f - i * step;
          const s = g < 0 ? 0 : spring({ frame: g, fps, config: { damping: 13, stiffness: 320, mass: 0.4 } });
          const letter = <span key={i} style={{ ...wordStyle(size, fill, stroke), display: "inline-block", minWidth: ch === " " ? size * 0.25 : undefined,
            transform: `translateY(${(1 - s) * 40}px) scale(${s})`, opacity: g < 0 ? 0 : 1 }}>{ch}</span>;
          if (i !== typed - 1) return letter;
          // the caret follows the last typed letter (zero-width, so the word doesn't move)
          return <React.Fragment key={i}>{letter}<span style={{ position: "relative", display: "inline-block", width: 0, height: size }}>
            <span style={{ position: "absolute", left: 10, top: size * 0.05, width: size * 0.09, height: size * 0.9,
              background: accent, boxShadow: "0 0 0 4px #000",
              opacity: typed < chars.length || Math.floor(sec * 4) % 2 === 0 ? 1 : 0 }} />
          </span></React.Fragment>;
        })}
      </div>,
    );
  }

  if (variant === "glitch") {
    // RGB split + sliced jitter that settles into the word (and glitches out again)
    const tail = total - f < 0.16 * fps;
    const power = tail ? interpolate(total - f, [0, 0.16 * fps], [1, 0.2], clamp)
      : interpolate(f, [0, 0.4 * fps], [1, 0], clamp);
    const r = (n: number) => random(`gk-${index}-${Math.floor(f / 2)}-${n}`);
    const split = 6 + 26 * power;
    const flick = power > 0.5 && r(9) < 0.18 ? 0.2 : 1;
    const base = { ...wordStyle(size, fill, stroke), position: "absolute" as const, left: 0, top: 0 };
    const ghost = (color: string, dx: number) => (
      <div style={{ ...base, color, WebkitTextStroke: "0px", textShadow: "none", transform: `translateX(${dx}px)`,
        opacity: 0.85, mixBlendMode: "screen" }}>{k.text}</div>
    );
    const slices = [0, 1, 2, 3].map((i) => (
      <div key={i} style={{ ...base, clipPath: `inset(${i * 25}% 0 ${100 - (i + 1) * 25}% 0)`,
        transform: `translateX(${(r(i) - 0.5) * 70 * power}px)` }}>{k.text}</div>
    ));
    return row(
      <div style={{ position: "relative", opacity: flick * Math.min(1, f / 2 + 0.3) * (tail ? 0.4 + 0.6 * out : 1) }}>
        <div style={{ ...wordStyle(size, fill, stroke), visibility: "hidden" }}>{k.text}</div>
        {ghost("#00F0FF", -split)}
        {ghost("#FF0050", split)}
        {slices}
      </div>,
    );
  }

  if (variant === "flip") {
    // 3D flip down from the top edge, overshoots and settles
    const s = spring({ frame: f, fps, config: { damping: 11, stiffness: 160, mass: 0.7 } });
    const rot = (1 - s) * -105 + (1 - out) * 90;
    return row(
      <div style={{ perspective: 900 }}>
        <div style={{ ...wordStyle(size, fill, stroke), transform: `rotateX(${rot}deg)`, transformOrigin: "50% 0%",
          opacity: Math.min(1, f / 4) * out }}>{k.text}</div>
      </div>,
    );
  }

  if (variant === "stamp") {
    // stamped down at an angle, ink splats behind it
    const land = 0.1 * fps;
    const p = Math.min(1, f / land);
    const scale = f < land ? 1.9 - 0.9 * easeIn2(p) : 1 - 0.05 * Math.exp(-(f - land) / 3);
    const tilt = index % 2 ? 6 : -6;
    const splat = Array.from({ length: 9 }, (_, i) => {
      const r = (n: number) => random(`st-${index}-${i}-${n}`);
      const g = Math.max(0, f - land);
      const grow = Math.min(1, g / (0.08 * fps));
      const ang = r(0) * Math.PI * 2;
      const dist = (0.35 + r(1) * 0.3);
      const d = (i === 0 ? 0 : 1);
      const w = i === 0 ? textW + 70 : size * (0.25 + r(2) * 0.45);
      const h = i === 0 ? size * 1.15 : w;
      return <div key={i} style={{ position: "absolute", left: "50%", top: size * 0.5,
        width: w, height: h, marginLeft: -w / 2, marginTop: -h / 2, borderRadius: i === 0 ? "38% 46% 40% 52%" : "50%",
        background: accent, opacity: (i === 0 ? 0.92 : 0.85) * out,
        transform: `translate(${d * Math.cos(ang) * (textW / 2 + 10) * dist * 1.6}px, ${d * Math.sin(ang) * size * dist * 1.3}px) scale(${grow}) rotate(${tilt}deg)` }} />;
    });
    return row(<>
      {f >= land ? splat : null}
      <div style={{ ...wordStyle(size, fill, stroke), transform: `scale(${scale}) rotate(${tilt}deg)`,
        opacity: Math.min(1, f / 2) * out }}>{k.text}</div>
    </>);
  }

  if (variant === "slide") {
    // a colour bar wipes across, the word slides out from behind it, the bar shrinks to an underline
    const barW = textW + 70;
    const a = interpolate(f, [0, 0.16 * fps], [0, 1], { ...clamp, easing: easeOut3 });
    const b = interpolate(f, [0.16 * fps, 0.34 * fps], [0, 1], { ...clamp, easing: easeOut3 });
    const barLeft = b * barW; // shrinks from the left
    const barTop = interpolate(b, [0, 1], [-size * 0.08, size * 1.02]);
    const barH = interpolate(b, [0, 1], [size * 1.2, size * 0.14]);
    const reveal = Math.max(0, Math.min(1, (f - 0.1 * fps) / (0.2 * fps)));
    const exitX = (1 - out) * width * 0.6;
    return row(
      <div style={{ position: "relative", width: barW, transform: `translateX(${exitX}px)`, opacity: out }}>
        <div style={{ display: "flex", justifyContent: "center", clipPath: `inset(-40% ${100 - reveal * 100}% -40% -10%)` }}>
          <div style={{ ...wordStyle(size, fill, stroke), transform: `translateX(${(1 - reveal) * -50}px)` }}>{k.text}</div>
        </div>
        <div style={{ position: "absolute", left: barLeft * (b < 1 ? 1 : 0) + (b >= 1 ? barW * 0.1 : 0), top: barTop,
          width: b >= 1 ? barW * 0.8 : Math.max(0, barW * a - barLeft), height: barH, background: accent,
          boxShadow: "0 6px 0 rgba(0,0,0,0.85)", borderRadius: 6 }} />
      </div>,
    );
  }

  // "spring": the original look
  const pop = spring({ frame: f, fps, config: { damping: 9, stiffness: 210, mass: 0.6 } });
  const scale = pop * interpolate(out, [0, 1], [0.6, 1]);
  const tilt = (index % 2 ? 4 : -4) * (1 - pop * 0.5);
  const wobble = Math.sin(sec * 9) * 1.2 * interpolate(f, [0, 0.6 * fps], [1, 0], clamp);
  const glow = interpolate(f, [0, 0.25 * fps], [1, 0], clamp);
  return row(<>
    {/* soft burst behind the word as it lands */}
    <div
      style={{
        position: "absolute",
        top: -size * 0.6,
        width: size * 4.5,
        height: size * 2.2,
        borderRadius: "50%",
        background: `radial-gradient(closest-side, rgba(255,255,255,0.85), ${fill}59 55%, ${fill}00)`,
        opacity: glow * out,
        transform: `scale(${0.5 + pop})`,
      }}
    />
    <div style={{ ...wordStyle(size, fill, stroke), transform: `scale(${scale}) rotate(${tilt + wobble}deg)`, opacity: out }}>
      {k.text}
    </div>
  </>);
};

// ---------------------------------------------------------------------------
// Emoji burst: one big emoji at the caption line plus small ones, 5 styles.
// ---------------------------------------------------------------------------
const BURST_LEN = timing.emojiBurst;

const Emo: React.FC<{ x: number; y: number; size: number; scale?: number; rot?: number; opacity?: number; shadow?: boolean;
  blur?: number; children: React.ReactNode }> = ({ x, y, size, scale = 1, rot = 0, opacity = 1, shadow, blur, children }) => (
  <div style={{ position: "absolute", left: x - size * 0.7, top: y - size * 0.62, width: size * 1.4, textAlign: "center",
    fontSize: size, lineHeight: 1.2, fontFamily: EMOJI_FONT, transform: `scale(${scale}) rotate(${rot}deg)`, opacity,
    filter: [shadow ? "drop-shadow(0 10px 14px rgba(0,0,0,0.5))" : "", blur ? `blur(${blur}px)` : ""].join(" ") || undefined }}>
    {children}
  </div>
);

/** side = 0: centred over the captions (gaming); -1 / 1: up the left / right edge (talking head,
 *  so the burst never covers the face). */
const EmojiPop: React.FC<{ e: EmojiBurst; y: number; seed: number; side?: number }> = ({ e, y, seed, side = 0 }) => {
  const { fps, width } = useVideoConfig();
  const cx = side === 0 ? width / 2 : side < 0 ? width * 0.13 : width * 0.87;
  const spread = side === 0 ? 0.75 : 0.16;
  const f = useSince(e.t);
  const total = Math.round(BURST_LEN * fps);
  if (f < 0 || f > total) return null;
  const fade = interpolate(f, [total - 0.35 * fps, total], [1, 0], clamp);
  const variant = pick<EmojiVariant>(e.variant, styles.emoji, "fountain");
  const bigSize = side === 0 ? 170 : 140;
  const by = y - 145; // centre of the big emoji
  const r = (i: number, n: number) => random(`${seed}-${variant}-${i}-${n}`);

  if (variant === "orbit") {
    // small ones circle the big one on a tilted ring that opens up
    const big = spring({ frame: f, fps, config: { damping: 9, stiffness: 200, mass: 0.6 } });
    const open = spring({ frame: f - 4, fps, config: { damping: 14, stiffness: 120 } });
    const rx = (side === 0 ? width * 0.3 : width * 0.11) * open;
    const ry = (side === 0 ? 150 : 210) * open;
    const spin = (f / fps) * 3.2;
    const n = side === 0 ? 7 : 5;
    const ring = Array.from({ length: n }, (_, i) => {
      const a = (i / n) * Math.PI * 2 + spin;
      const depth = (Math.sin(a) + 1) / 2; // 0 back .. 1 front
      return { z: depth, el: <Emo key={i} x={cx + Math.cos(a) * rx} y={by - 20 + Math.sin(a) * ry} size={78}
        scale={open * (0.6 + 0.5 * depth)} opacity={fade * (0.55 + 0.45 * depth)}>{e.emoji}</Emo> };
    });
    const back = ring.filter((o) => o.z < 0.5).map((o) => o.el);
    const front = ring.filter((o) => o.z >= 0.5).map((o) => o.el);
    return <>
      {back}
      <Emo x={cx} y={by} size={bigSize} scale={big} rot={Math.sin(f / fps * 6) * 8} opacity={fade} shadow>{e.emoji}</Emo>
      {front}
    </>;
  }

  if (variant === "rain") {
    // small ones rain down from above, the big one drops in and bounces
    const drops = Array.from({ length: side === 0 ? 10 : 6 }, (_, i) => {
      const delay = r(i, 0) * 0.45 * fps;
      const g = (f - delay) / fps;
      if (g < 0) return null;
      const x = cx + (r(i, 1) - 0.5) * width * spread;
      const yy = y - 760 + 900 * g * g + 120 * g;
      if (yy > y - 40) return null;
      return <Emo key={i} x={x} y={yy} size={64 + r(i, 2) * 40} rot={(r(i, 3) - 0.5) * 60 + g * 200 * (r(i, 4) - 0.5)}
        opacity={fade * Math.min(1, g * 8)}>{e.emoji}</Emo>;
    });
    const fall = spring({ frame: f, fps, config: { damping: 8, stiffness: 180, mass: 0.7 } });
    const squash = 1 + 0.12 * Math.sin(Math.min(1, f / (0.3 * fps)) * Math.PI) * (fall > 0.9 ? 1 : 0);
    return <>
      {drops}
      <div style={{ position: "absolute", left: 0, top: 0, transform: `translateY(${(1 - fall) * -520}px)` }}>
        <Emo x={cx} y={by} size={bigSize} scale={squash} opacity={fade} shadow>{e.emoji}</Emo>
      </div>
    </>;
  }

  if (variant === "slap") {
    // slaps in from the side with motion-blur ghosts, wobbles, a few small ones get knocked off
    const dir = side !== 0 ? side : seed % 2 ? 1 : -1; // comes from this side
    const land = 0.13 * fps;
    const p = Math.min(1, f / land);
    const off = (1 - easeOut3(p)) * width * 0.75 * dir;
    const wob = f >= land ? Math.sin((f - land) / fps * 26) * 22 * Math.exp(-(f - land) / (0.18 * fps)) : -dir * 25;
    const ghosts = f < land + 6 ? [1, 2, 3, 4].map((i) => (
      <Emo key={`g${i}`} x={cx + off + dir * i * 55 * (1 - p * 0.7)} y={by} size={bigSize} blur={3 + i * 2}
        opacity={fade * (0.5 - i * 0.1) * (f < land ? 1 : 1 - (f - land) / 6)}>{e.emoji}</Emo>
    )) : null;
    const knocked = f >= land ? Array.from({ length: 5 }, (_, i) => {
      const g = (f - land) / fps;
      const vx = -dir * (300 + r(i, 0) * 500) * (side === 0 ? 1 : 0.3);
      const vy = -(500 + r(i, 1) * 500);
      return <Emo key={`k${i}`} x={cx + vx * g} y={by + vy * g + 1300 * g * g} size={70} rot={g * 500 * -dir}
        scale={0.7 + r(i, 2) * 0.4} opacity={fade * Math.max(0, 1 - g * 1.2)}>{e.emoji}</Emo>;
    }) : null;
    const lines = f >= land && f < land + 0.25 * fps ? [0, 1, 2].map((i) => (
      <div key={`l${i}`} style={{ position: "absolute", left: cx - dir * bigSize * 0.75 - 40, top: by - 60 + i * 50,
        width: 80 * (1 - (f - land) / (0.25 * fps)), height: 10, borderRadius: 5, background: "#fff",
        boxShadow: "0 0 0 3px rgba(0,0,0,0.6)", transform: `rotate(${(i - 1) * 18 * -dir}deg)` }} />
    )) : null;
    return <>
      {ghosts}
      {knocked}
      {lines}
      <Emo x={cx + off} y={by} size={bigSize} rot={wob} opacity={fade} shadow>{e.emoji}</Emo>
    </>;
  }

  if (variant === "punch") {
    // zooms out of the screen at you with radial lines, small ones explode outwards
    const p = Math.min(1, f / (0.14 * fps));
    const scale = f < 0.14 * fps ? 3.2 - 2.2 * easeOut3(p) : 1 + 0.08 * Math.sin((f / fps) * 20) * Math.exp(-f / (0.2 * fps));
    const lp = f / (0.45 * fps);
    const R = side === 0 ? 330 : 170;
    const rays = lp < 1 ? (
      <svg width={R * 2} height={R * 2} style={{ position: "absolute", left: cx - R, top: by - R, opacity: (1 - lp) * fade }}>
        {Array.from({ length: 18 }, (_, i) => {
          const a = (i / 18) * Math.PI * 2 + 0.1;
          const r0 = R * (0.3 + 0.5 * lp);
          const r1 = R * (0.6 + 0.4 * lp) * (i % 2 ? 0.85 : 1);
          const w = 0.05;
          return <polygon key={i} fill={i % 3 ? "#fff" : "#FFE500"} points={`${R + Math.cos(a) * r0},${R + Math.sin(a) * r0} ${R + Math.cos(a - w) * r1},${R + Math.sin(a - w) * r1} ${R + Math.cos(a + w) * r1},${R + Math.sin(a + w) * r1}`} />;
        })}
      </svg>
    ) : null;
    const sparks = Array.from({ length: 8 }, (_, i) => {
      const g = f / total;
      const a = (i / 8) * Math.PI * 2 + r(i, 0);
      const d = (side === 0 ? 380 : 150) * easeOut3(Math.min(1, g * 1.6));
      return <Emo key={i} x={cx + Math.cos(a) * d} y={by + Math.sin(a) * d * 0.7} size={66} scale={0.5 + 0.5 * Math.min(1, g * 4)}
        rot={(r(i, 1) - 0.5) * 90} opacity={fade * Math.max(0, 1 - g)}>{e.emoji}</Emo>;
    });
    return <>
      {rays}
      {sparks}
      <Emo x={cx} y={by} size={bigSize} scale={scale} opacity={fade * Math.min(1, f / 2 + 0.3)} shadow>{e.emoji}</Emo>
    </>;
  }

  // "fountain": the original look
  const big = spring({ frame: f, fps, config: { damping: 7, stiffness: 240, mass: 0.5 } });
  const bigRot = Math.sin(f / fps * 14) * 12 * interpolate(f, [0, 0.8 * fps], [1, 0.15], clamp);
  const small = Array.from({ length: 6 }, (_, i) => {
    const rr = (n: number) => random(`${seed}-${i}-${n}`);
    const delay = Math.round(rr(0) * 0.25 * fps);
    const g = f - delay;
    if (g < 0) return null;
    const p = interpolate(g, [0, total - delay], [0, 1], clamp);
    const dx = (rr(1) - 0.5) * width * spread;
    const rise = 260 + rr(2) * 380;
    const s = spring({ frame: g, fps, config: { damping: 12, stiffness: 200 } }) * (0.55 + rr(3) * 0.5);
    return (
      <div
        key={i}
        style={{
          position: "absolute",
          left: cx + dx * Math.sqrt(p) - 45,
          top: y - 60 - rise * (1 - (1 - p) * (1 - p)),
          fontSize: 90,
          fontFamily: EMOJI_FONT,
          transform: `scale(${s}) rotate(${(rr(4) - 0.5) * 70 * p}deg)`,
          opacity: fade,
        }}
      >
        {e.emoji}
      </div>
    );
  });

  return (
    <>
      {small}
      <div
        style={{
          position: "absolute",
          left: cx - 120,
          width: 240,
          top: y - 250,
          textAlign: "center",
          fontSize: bigSize,
          fontFamily: EMOJI_FONT,
          transform: `scale(${big}) rotate(${bigRot}deg)`,
          opacity: fade,
          filter: "drop-shadow(0 10px 14px rgba(0,0,0,0.5))",
        }}
      >
        {e.emoji}
      </div>
    </>
  );
};

// ---------------------------------------------------------------------------
// Cut transition over the gameplay that hides a jump cut: 5 looks.
// ---------------------------------------------------------------------------
const CutStreak: React.FC<{ t: number; top: number; height: number; variant?: string; seed: number }> = (
  { t, top, height, variant, seed }) => {
  const { fps, width } = useVideoConfig();
  const f = useSince(t) + Math.round(timing.cutLead * fps); // starts just before the cut
  const total = Math.round(timing.cutLen * fps);
  if (f < 0 || f > total) return null;
  const v = pick<CutVariant>(variant, styles.cut, "sweep");
  const p = f / total;
  const band = (children: React.ReactNode) => (
    <div style={{ position: "absolute", left: 0, top, width, height, overflow: "hidden" }}>{children}</div>
  );

  if (v === "flash") {
    const a = interpolate(p, [0, 0.3, 1], [0, 0.85, 0], clamp);
    return band(<div style={{ position: "absolute", inset: 0, opacity: a,
      background: "radial-gradient(circle at 50% 45%, #fff 0%, #fff 45%, rgba(255,250,220,0.9) 100%)" }} />);
  }

  if (v === "whip") {
    // whip pan: blurred horizontal speed streaks rush across
    const lines = Array.from({ length: 16 }, (_, i) => {
      const r = (n: number) => random(`wh-${seed}-${i}-${n}`);
      const len = width * (0.5 + r(0) * 0.9);
      const x = interpolate(p, [0, 1], [-len - r(1) * width * 0.4, width + r(2) * width * 0.3]);
      return <div key={i} style={{ position: "absolute", left: x, top: r(3) * height, width: len, height: 8 + r(4) * 30,
        borderRadius: 30, background: "linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,0.85) 70%, rgba(255,255,255,0))",
        filter: "blur(5px)" }} />;
    });
    return band(<>
      <div style={{ position: "absolute", inset: 0, background: "#fff", opacity: 0.22 * Math.sin(Math.PI * p) }} />
      {lines}
    </>);
  }

  if (v === "rgb") {
    // RGB split glitch bands that jump every frame
    const bars = Array.from({ length: 9 }, (_, i) => {
      const r = (n: number) => random(`rg-${seed}-${i}-${n}-${Math.floor(f / 2)}`);
      const colors = ["rgba(255,0,70,0.42)", "rgba(0,240,255,0.42)", "rgba(255,255,255,0.4)"];
      return <div key={i} style={{ position: "absolute", left: (r(0) - 0.5) * 160, top: r(1) * height, width,
        height: 10 + r(2) * 90, background: colors[i % 3], mixBlendMode: "screen" }} />;
    });
    return band(<div style={{ position: "absolute", inset: 0, opacity: Math.sin(Math.PI * p) * 1.2 }}>
      {bars}
      <div style={{ position: "absolute", inset: 0, borderLeft: "14px solid rgba(255,0,70,0.5)",
        borderRight: "14px solid rgba(0,240,255,0.5)" }} />
    </div>);
  }

  if (v === "zoom") {
    // zoom punch: speed lines rush in from the edges toward the centre + white edge glow
    const cx = width / 2;
    const cy = height * 0.45;
    const reach = Math.hypot(width, height) * 0.62;
    const k = Math.sin(Math.PI * p);
    const lines = Array.from({ length: 40 }, (_, i) => {
      const r = (n: number) => random(`zm-${seed}-${i}-${n}`);
      const a = (i / 40) * Math.PI * 2 + r(0) * 0.1;
      const inner = reach * (1 - 0.55 * k * (0.7 + r(1) * 0.3));
      const w = 3 + r(2) * 9;
      const x1 = cx + Math.cos(a) * inner;
      const y1 = cy + Math.sin(a) * inner;
      const x2 = cx + Math.cos(a) * reach;
      const y2 = cy + Math.sin(a) * reach;
      return <polygon key={i} points={`${x1},${y1} ${x2 + Math.sin(a) * w},${y2 - Math.cos(a) * w} ${x2 - Math.sin(a) * w},${y2 + Math.cos(a) * w}`}
        fill="rgba(255,255,255,0.9)" />;
    });
    return band(<>
      <svg width={width} height={height} style={{ position: "absolute", inset: 0 }}>{lines}</svg>
      <div style={{ position: "absolute", inset: 0, opacity: k,
        background: "radial-gradient(circle at 50% 45%, rgba(255,255,255,0) 45%, rgba(255,255,255,0.75) 100%)" }} />
    </>);
  }

  // "sweep": the original diagonal light sweep
  const x = interpolate(f, [0, total], [-width * 0.9, width * 1.1]);
  return band(
    <div
      style={{
        position: "absolute",
        left: x,
        top: -height * 0.2,
        width: width * 0.55,
        height: height * 1.4,
        transform: "skewX(-18deg)",
        background:
          "linear-gradient(90deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.55) 45%, rgba(255,255,255,0.8) 50%, rgba(255,255,255,0.55) 55%, rgba(255,255,255,0) 100%)",
      }}
    />,
  );
};

// ---------------------------------------------------------------------------
// Shockwave on the biggest moment (lands with the shake + boom): rings, burst, ripple.
// ---------------------------------------------------------------------------
const Shockwave: React.FC<{ t: number; cx: number; cy: number; variant?: string }> = ({ t, cx, cy, variant }) => {
  const { fps } = useVideoConfig();
  const f = useSince(t);
  const total = Math.round(timing.shockLen * fps);
  if (f < 0 || f > total) return null;
  const v = pick<ShockVariant>(variant, styles.shock, "rings");
  const p = interpolate(f, [0, total], [0, 1], { ...clamp, easing: (x) => 1 - Math.pow(1 - x, 3) });

  if (v === "burst") {
    // comic star burst: spikes shoot out, a hot flash in the middle
    const R = 120 + p * 640;
    const n = 16;
    const pts = Array.from({ length: n * 2 }, (_, i) => {
      const a = (i / (n * 2)) * Math.PI * 2;
      const rr = i % 2 ? R * 0.55 : R;
      return `${R + Math.cos(a) * rr},${R + Math.sin(a) * rr}`;
    }).join(" ");
    return <>
      <svg width={R * 2} height={R * 2} style={{ position: "absolute", left: cx - R, top: cy - R, opacity: 0.9 * (1 - p),
        transform: `rotate(${p * 25}deg)` }}>
        <polygon points={pts} fill="none" stroke="#FFE500" strokeWidth={Math.max(3, 26 * (1 - p))} strokeLinejoin="round" />
      </svg>
      <div style={{ position: "absolute", left: cx - 220, top: cy - 220, width: 440, height: 440, borderRadius: "50%",
        background: "radial-gradient(closest-side, rgba(255,255,255,0.95), rgba(255,200,0,0.5) 60%, rgba(255,120,0,0))",
        opacity: interpolate(f, [0, 0.35 * total], [1, 0], clamp), transform: `scale(${0.6 + p})` }} />
    </>;
  }

  if (v === "ripple") {
    // three thin coloured ripples, one after the other
    const rings = [
      { lag: 0, c: "0,240,255" },
      { lag: 0.14, c: "255,60,200" },
      { lag: 0.28, c: "255,255,255" },
    ].map(({ lag, c }, i) => {
      const q = Math.max(0, p - lag) / (1 - lag);
      if (q <= 0) return null;
      const r = 30 + q * 680;
      return <div key={i} style={{ position: "absolute", left: cx - r, top: cy - r, width: r * 2, height: r * 2, borderRadius: "50%",
        border: `${Math.max(2, 14 * (1 - q))}px solid rgba(${c},${0.95 * (1 - q)})`, boxShadow: `0 0 30px rgba(${c},${0.6 * (1 - q)})` }} />;
    });
    return <>{rings}</>;
  }

  // "rings": the original two white rings
  const rings = [0, 0.12].map((lag, i) => {
    const q = Math.max(0, p - lag) / (1 - lag);
    const r = 40 + q * 760;
    return (
      <div
        key={i}
        style={{
          position: "absolute",
          left: cx - r,
          top: cy - r,
          width: r * 2,
          height: r * 2,
          borderRadius: "50%",
          border: `${Math.max(2, 34 * (1 - q))}px solid rgba(255,255,255,${0.9 * (1 - q)})`,
          boxShadow: `0 0 40px rgba(255,229,0,${0.6 * (1 - q)})`,
        }}
      />
    );
  });
  return <>{rings}</>;
};

// ---------------------------------------------------------------------------
// End card over the last seconds: red pill, yellow tag, neon box.
// ---------------------------------------------------------------------------
const END_LEN = timing.endCard;

const EndCard: React.FC<{ text: string; variant?: string; at?: number; len?: number }> = ({ text, variant, at, len }) => {
  const { fps, durationInFrames, height, width } = useVideoConfig();
  const frame = useCurrentFrame();
  const total = Math.round((len || END_LEN) * fps);
  const start = at != null ? Math.round(at * fps) : durationInFrames - Math.round(END_LEN * fps);
  const f = frame - start;
  if (!text || f < 0 || f > total) return null;
  const v = pick<EndVariant>(variant, styles.end, "pill");
  // looping short: the card slides away before the loop seam
  const leave = at != null ? Math.min(1, Math.max(0, (total - f) / (0.25 * fps))) : 1;
  const s = spring({ frame: f, fps, config: { damping: 11, stiffness: 170 } }) * leave;
  const bell = Math.sin(f / fps * 22) * 18 * Math.max(0, 1 - f / (1.2 * fps));
  const press = f > 0.9 * fps && f < 1.1 * fps ? 0.94 : 1;
  const bellEl = (size: number) => (
    <span style={{ fontFamily: EMOJI_FONT, fontSize: size, transform: `rotate(${bell}deg)`, display: "inline-block" }}>🔔</span>
  );

  if (v === "tag") {
    // yellow slanted tag slides in from the left, black text, hard shadow
    const x = (1 - s) * -width;
    return (
      <div style={{ position: "absolute", left: 0, right: 0, top: height - 350, display: "flex", justifyContent: "center",
        transform: `translateX(${x}px)` }}>
        <div style={{ display: "flex", alignItems: "center", gap: 20, padding: "22px 56px", background: "#FFE500",
          border: "6px solid #000", boxShadow: "12px 12px 0 #000", transform: `skewX(-10deg) scale(${press})` }}>
          <span style={{ transform: "skewX(10deg)", display: "inline-block" }}>{bellEl(70)}</span>
          <span style={{ fontFamily: "Anton", fontSize: 78, color: "#000", letterSpacing: 2, transform: "skewX(10deg)",
            display: "inline-block" }}>{text}</span>
          <span style={{ fontFamily: "Anton", fontSize: 70, color: "#FF2D2D", transform: `translateX(${Math.sin(f / fps * 10) * 8}px) skewX(10deg)`,
            display: "inline-block" }}>{"▶"}</span>
        </div>
      </div>
    );
  }

  if (v === "neon") {
    // dark box with a flickering neon outline pops up
    const pop = spring({ frame: f, fps, config: { damping: 10, stiffness: 220, mass: 0.6 } });
    const flick = f < 0.35 * fps ? (random(`neon-${Math.floor(f / 2)}`) > 0.35 ? 1 : 0.25) : 1;
    return (
      <div style={{ position: "absolute", left: 0, right: 0, top: height - 360, display: "flex", justifyContent: "center" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 22, padding: "24px 50px", borderRadius: 26,
          background: "rgba(8,6,24,0.88)", border: `5px solid rgba(59,232,255,${flick})`,
          boxShadow: `0 0 ${28 * flick}px rgba(59,232,255,0.9), inset 0 0 ${22 * flick}px rgba(59,232,255,0.5), 0 18px 40px rgba(0,0,0,0.5)`,
          transform: `scale(${pop * press})` }}>
          {bellEl(70)}
          <span style={{ fontFamily: "Montserrat", fontWeight: 800, fontSize: 66, color: "#fff", letterSpacing: 2,
            textShadow: `0 0 ${18 * flick}px rgba(255,80,220,0.95), 0 0 4px #fff` }}>{text}</span>
        </div>
      </div>
    );
  }

  // "pill": the original red pill
  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        top: height - 360 + (1 - s) * 420,
        display: "flex",
        justifyContent: "center",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 22,
          padding: "26px 52px",
          borderRadius: 999,
          background: "linear-gradient(180deg, #FF2D2D, #D90000)",
          boxShadow: "0 12px 0 #7A0000, 0 20px 40px rgba(0,0,0,0.5)",
          transform: `scale(${press})`,
        }}
      >
        {bellEl(74)}
        <span style={{ fontFamily: "Montserrat", fontWeight: 800, fontSize: 68, color: "#fff", letterSpacing: 1 }}>
          {text}
        </span>
      </div>
    </div>
  );
};

export const Overlay: React.FC<OverlayProps> = (p) => {
  useFonts();
  const keyY = p.keywordY ?? p.gameTop + p.gameHeight * 0.16;
  return (
    <AbsoluteFill style={{ backgroundColor: "transparent" }}>
      {p.cuts.map((t, i) => (
        <CutStreak key={`c${i}`} t={t} top={p.gameTop} height={p.gameHeight} variant={p.cutVariants?.[i]} seed={i} />
      ))}
      {p.hits.map((t, i) => (
        <Shockwave key={`h${i}`} t={t} cx={p.width / 2} cy={p.gameTop + p.gameHeight * 0.45} variant={p.hitVariants?.[i]} />
      ))}
      {p.keywords.map((k, i) => (
        <KeywordPop key={`k${i}`} k={k} y={keyY} index={i} />
      ))}
      {p.emojis.map((e, i) => (
        <EmojiPop key={`e${i}`} e={e} y={p.captionY} seed={i}
          side={p.gameHeight > p.height * 0.9 ? (i % 2 ? 1 : -1) : 0} />
      ))}
      <FunLayer fx={p.fx || []} stickers={p.stickers || []} top={p.gameTop} height={p.gameHeight} />
      <CardsLayer cards={p.cards || []} marks={p.marks || []} L={p} />
      {p.look === "venom" ? (
        p.endCard ? <SubscribeEnd L={p} seconds={timing.endCard} duration={p.duration} /> : null
      ) : (
        <EndCard text={p.endCard} variant={p.endVariant} at={p.endCardAt} len={p.endCardLen} />
      )}
    </AbsoluteFill>
  );
};

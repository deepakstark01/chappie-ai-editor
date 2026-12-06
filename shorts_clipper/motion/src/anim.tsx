// Framer-Motion-style animation kit for the UI cards (Remotion frames instead of a live DOM).
//
// Every card gets a "look": an entrance variant, an exit variant, a per-letter text effect, an optional
// shine sweep and an optional idle float. Looks are picked from the card's own text (deterministic, so a
// re-render gives the same video) and no two cards in one short share an entrance.
import React, { createContext, useContext } from "react";
import { Easing, interpolate, random, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { Card } from "./types";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const c01 = (v: number) => Math.min(1, Math.max(0, v));

/** Spring presets, named like Framer Motion transitions. */
export const SPRINGS = {
  snappy: { damping: 20, stiffness: 320, mass: 0.6 },
  bouncy: { damping: 9, stiffness: 230, mass: 0.6 },
  gentle: { damping: 18, stiffness: 120, mass: 0.8 },
  wobbly: { damping: 6, stiffness: 170, mass: 0.7 },
  heavy: { damping: 13, stiffness: 140, mass: 1.3 },
} as const;
type SpringName = keyof typeof SPRINGS;

export type Enter = "slideBlur" | "pop" | "flip" | "wipe" | "drop" | "zoomBlur" | "swing" | "rise3d" | "unfold";
export type Exit = "fade" | "slideBlur" | "flip" | "wipe" | "shrink" | "fly";
export type TextFx = "rise" | "pop" | "blur" | "wave";
export type Look = { enter: Enter; exit: Exit; text: TextFx; shine: boolean; float: boolean; side: 1 | -1; pal: Palette };

/** Card colour themes. Every card in a short gets a different one. */
export type Palette = {
  name: string; dark: boolean; bg: string; edgeA: string; edgeB: string; accent: string; accentInk: string;
  text: string; sub: string; glow: string; row: string;
};
export const PALETTES: Palette[] = [
  { name: "violet", dark: true, bg: "linear-gradient(135deg,#1E0B3A 0%,#3B1676 55%,#6D28D9 100%)", edgeA: "#C084FC",
    edgeB: "#F472B6", accent: "#F0ABFC", accentInk: "#1E0B3A", text: "#FFFFFF", sub: "rgba(240,228,255,0.80)",
    glow: "rgba(192,132,252,0.55)", row: "rgba(255,255,255,0.08)" },
  { name: "ocean", dark: true, bg: "linear-gradient(135deg,#031A26 0%,#073B57 55%,#0E7490 100%)", edgeA: "#22D3EE",
    edgeB: "#818CF8", accent: "#67E8F9", accentInk: "#032330", text: "#FFFFFF", sub: "rgba(207,250,254,0.80)",
    glow: "rgba(34,211,238,0.50)", row: "rgba(255,255,255,0.08)" },
  { name: "sunset", dark: true, bg: "linear-gradient(135deg,#3B0A1E 0%,#8A1C3F 50%,#EA580C 100%)", edgeA: "#FDBA74",
    edgeB: "#F43F5E", accent: "#FED7AA", accentInk: "#3B0A1E", text: "#FFFFFF", sub: "rgba(255,232,220,0.85)",
    glow: "rgba(251,146,60,0.55)", row: "rgba(255,255,255,0.10)" },
  { name: "lime", dark: true, bg: "linear-gradient(135deg,#07090A 0%,#141C10 60%,#24380F 100%)", edgeA: "#C6FF3D",
    edgeB: "#2BD96B", accent: "#D9FF7A", accentInk: "#0B1405", text: "#FFFFFF", sub: "rgba(232,255,205,0.75)",
    glow: "rgba(198,255,61,0.45)", row: "rgba(255,255,255,0.07)" },
  { name: "gold", dark: true, bg: "linear-gradient(135deg,#140E02 0%,#3A2806 55%,#7C5606 100%)", edgeA: "#FDE68A",
    edgeB: "#F59E0B", accent: "#FDE68A", accentInk: "#241703", text: "#FFF8E1", sub: "rgba(255,240,205,0.80)",
    glow: "rgba(252,211,77,0.45)", row: "rgba(255,255,255,0.08)" },
  { name: "cherry", dark: true, bg: "linear-gradient(135deg,#22030C 0%,#5F0B24 55%,#BE123C 100%)", edgeA: "#FB7185",
    edgeB: "#FBBF24", accent: "#FECDD3", accentInk: "#2A0510", text: "#FFFFFF", sub: "rgba(255,225,232,0.82)",
    glow: "rgba(251,113,133,0.55)", row: "rgba(255,255,255,0.09)" },
  { name: "mint", dark: false, bg: "linear-gradient(135deg,#FFFFFF 0%,#ECFFF7 55%,#BDF5DD 100%)", edgeA: "#10B981",
    edgeB: "#06B6D4", accent: "#047857", accentInk: "#FFFFFF", text: "#062A1E", sub: "rgba(6,42,30,0.65)",
    glow: "rgba(16,185,129,0.50)", row: "rgba(4,120,87,0.08)" },
  { name: "sky", dark: false, bg: "linear-gradient(135deg,#FFFFFF 0%,#EEF4FF 55%,#CFE0FF 100%)", edgeA: "#3B82F6",
    edgeB: "#A855F7", accent: "#1D4ED8", accentInk: "#FFFFFF", text: "#0B1533", sub: "rgba(11,21,51,0.62)",
    glow: "rgba(59,130,246,0.50)", row: "rgba(29,78,216,0.08)" },
];

const ENTER_SPRING: Record<Enter, SpringName> = {
  slideBlur: "snappy", pop: "bouncy", flip: "gentle", wipe: "snappy", drop: "bouncy",
  zoomBlur: "snappy", swing: "wobbly", rise3d: "gentle", unfold: "heavy",
};

/** Which entrances suit which card (a sticker should slam, an info card should glide). */
const POOLS: Record<Card["kind"], Enter[]> = {
  info: ["slideBlur", "flip", "wipe", "unfold", "rise3d", "swing"],
  list: ["slideBlur", "flip", "rise3d", "unfold", "wipe"],
  comment: ["rise3d", "drop", "pop", "unfold", "zoomBlur"],
  sticker: ["pop", "drop", "zoomBlur", "swing"],
  tag: ["pop", "flip", "unfold", "zoomBlur", "drop"],
};
const EXITS: Exit[] = ["fade", "slideBlur", "flip", "wipe", "shrink", "fly"];
const TEXTS: TextFx[] = ["rise", "pop", "blur", "wave"];

/** One look per card; entrances never repeat inside a short. */
export const pickLooks = (cards: Card[]): Look[] => {
  const used = new Set<Enter>();
  const usedPal = new Set<string>();
  return cards.map((c) => {
    const seed = `${c.kind}|${c.title || ""}|${c.text || ""}|${(c.items || []).join(",")}|${c.t}`;
    const r = (k: string) => random(`${seed}#${k}`);
    const pool = POOLS[c.kind] || POOLS.info;
    let j = Math.floor(r("enter") * pool.length);
    for (let n = 0; n < pool.length && used.has(pool[j]); n++) j = (j + 1) % pool.length;
    used.add(pool[j]);
    const side: 1 | -1 = c.kind === "info" ? 1 : c.kind === "list" ? -1 : r("side") < 0.5 ? 1 : -1;
    return {
      enter: pool[j],
      exit: EXITS[Math.floor(r("exit") * EXITS.length)],
      text: TEXTS[Math.floor(r("text") * TEXTS.length)],
      shine: r("shine") < 0.65,
      float: r("float") < 0.7,
      side,
      pal: (() => {
        let k = Math.floor(r("pal") * PALETTES.length);
        for (let n = 0; n < PALETTES.length && usedPal.has(PALETTES[k].name); n++) k = (k + 1) % PALETTES.length;
        usedPal.add(PALETTES[k].name);
        return PALETTES[k];
      })(),
    };
  });
};

type Part = { opacity: number; transform: string; blur: number; clip?: string; origin: string };

/** p = spring progress (0 → 1, may overshoot). side 1 = comes from the left. */
const enterStyle = (v: Enter, p: number, side: number, radius: number): Part => {
  const q = 1 - p;
  const qc = c01(q);
  const o = (k: number) => c01(p * k);
  switch (v) {
    case "slideBlur":
      return { opacity: o(1.4), transform: `translateX(${q * -240 * side}px)`, blur: qc * 16, origin: "center" };
    case "pop":
      return { opacity: o(3), transform: `scale(${Math.max(0, p)}) rotate(${q * -14 * side}deg)`, blur: 0, origin: "center" };
    case "flip":
      return { opacity: o(2), transform: `perspective(1200px) rotateX(${q * -95}deg)`, blur: qc * 4, origin: "50% 0%" };
    case "wipe":
      return {
        opacity: o(4), transform: `translateX(${q * -50 * side}px)`, blur: 0, origin: "center",
        clip: side > 0 ? `inset(0 ${qc * 100}% 0 0 round ${radius}px)` : `inset(0 0 0 ${qc * 100}% round ${radius}px)`,
      };
    case "drop":
      // falls in, squashes on landing (scaleY dips when the spring overshoots)
      return {
        opacity: o(3), transform: `translateY(${q * -460}px) scale(${1 - Math.min(0, q) * 0.5}, ${1 + Math.min(0, q) * 0.9})`,
        blur: qc * 6, origin: "50% 100%",
      };
    case "zoomBlur":
      return { opacity: o(2), transform: `scale(${1 + q * 0.9})`, blur: qc * 22, origin: "center" };
    case "swing":
      return { opacity: o(3), transform: `rotate(${q * -75 * side}deg)`, blur: 0, origin: side > 0 ? "0% 0%" : "100% 0%" };
    case "rise3d":
      return {
        opacity: o(1.6), transform: `perspective(1000px) translateY(${q * 180}px) rotateX(${q * 50}deg)`,
        blur: qc * 10, origin: "50% 100%",
      };
    case "unfold":
      return {
        opacity: o(4), transform: `scale(${c01(p * 1.15)}, ${0.25 + 0.75 * c01(p * 1.6 - 0.6) + (p > 1 ? (p - 1) * 0.6 : 0)})`,
        blur: 0, origin: side > 0 ? "0% 50%" : "100% 50%",
      };
  }
};

/** e = exit progress (0 → 1, eased). */
const exitStyle = (v: Exit, e: number, side: number, radius: number): Part => {
  switch (v) {
    case "fade":
      return { opacity: 1 - e, transform: `scale(${1 - 0.08 * e})`, blur: 0, origin: "center" };
    case "slideBlur":
      return { opacity: 1 - e, transform: `translateX(${e * 260 * side}px)`, blur: e * 14, origin: "center" };
    case "flip":
      return { opacity: 1 - e * 0.7, transform: `perspective(1200px) rotateX(${e * 92}deg)`, blur: 0, origin: "50% 100%" };
    case "wipe":
      return {
        opacity: 1, transform: "", blur: 0, origin: "center",
        clip: side > 0 ? `inset(0 0 0 ${e * 100}% round ${radius}px)` : `inset(0 ${e * 100}% 0 0 round ${radius}px)`,
      };
    case "shrink":
      return { opacity: 1 - e * e, transform: `scale(${1 - e}) rotate(${e * 16 * side}deg)`, blur: 0, origin: "center" };
    case "fly":
      return { opacity: 1 - e, transform: `translateY(${e * -320}px) scale(${1 - 0.15 * e})`, blur: e * 8, origin: "center" };
  }
};

type Ctx = { f: number; fps: number; p: number; look: Look };
const CardCtx = createContext<Ctx | null>(null);
/** Frame info of the card around this element (inside <Motion>). */
export const useCard = (): Ctx => {
  const c = useContext(CardCtx);
  if (!c) throw new Error("useCard() outside <Motion>");
  return c;
};

/**
 * Like <motion.div initial animate exit>: shows children from t for d seconds with the look's
 * entrance, exit, idle float and blur; null when off screen.
 */
export const Motion: React.FC<{
  t: number; d: number; look: Look; radius?: number; style?: React.CSSProperties; children: React.ReactNode;
}> = ({ t, d, look, radius = 30, style, children }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = frame - Math.round(t * fps);
  const total = Math.round(d * fps);
  if (f < 0 || f > total) return null;
  const p = spring({ frame: f, fps, config: SPRINGS[ENTER_SPRING[look.enter]] });
  const outLen = Math.round(0.3 * fps);
  const e = Easing.in(Easing.cubic)(interpolate(f, [total - outLen, total], [0, 1], clamp));
  const a = enterStyle(look.enter, p, look.side, radius);
  const b = exitStyle(look.exit, e, look.side, radius);
  const settle = interpolate(f, [0.55 * fps, 1.0 * fps], [0, 1], clamp);
  const idle = look.float
    ? `translateY(${Math.sin((f / fps) * 2.4) * 7 * settle}px) rotate(${Math.sin((f / fps) * 1.7 + 1) * 0.7 * settle}deg)`
    : "";
  const blur = a.blur + b.blur;
  const st: React.CSSProperties = {
    opacity: a.opacity * b.opacity,
    transform: [a.transform, b.transform, idle].filter(Boolean).join(" ") || undefined,
    filter: blur > 0.05 ? `blur(${blur.toFixed(2)}px)` : undefined,
    clipPath: e > 0 ? b.clip : a.clip,
    transformOrigin: e > 0 ? b.origin : a.origin,
    willChange: "transform, opacity, filter",
    ...style,
  };
  return (
    <CardCtx.Provider value={{ f, fps, p, look }}>
      <div style={st}>{children}</div>
    </CardCtx.Provider>
  );
};

/** Per-letter staggered text (Framer's staggerChildren). delay in seconds after the card appears. */
export const AnimText: React.FC<{
  text: string; delay?: number; fx?: TextFx; stagger?: number; style?: React.CSSProperties;
}> = ({ text, delay = 0.08, fx, stagger, style }) => {
  const { f, fps, look } = useCard();
  const mode = fx || look.text;
  const chars = Array.from(text);
  const st = stagger ?? Math.min(0.026, 0.4 / Math.max(1, chars.length));
  return (
    <span style={{ display: "inline-block", whiteSpace: "pre", ...style }}>
      {chars.map((ch, i) => {
        const g = f - Math.round((delay + i * st) * fps);
        const s = g < 0 ? 0 : spring({ frame: g, fps, config: mode === "pop" || mode === "wave" ? SPRINGS.bouncy : SPRINGS.snappy });
        const q = 1 - s;
        let tr = "";
        let filter: string | undefined;
        if (mode === "rise") tr = `translateY(${q * 0.6}em)`;
        else if (mode === "pop") tr = `scale(${Math.max(0, s)})`;
        else if (mode === "blur") {
          tr = `translateX(${q * -0.35}em)`;
          filter = c01(q) > 0.02 ? `blur(${(c01(q) * 10).toFixed(1)}px)` : undefined;
        } else tr = `translateY(${q * 0.8}em) rotate(${q * 24}deg)`;
        return (
          <span key={i} style={{ display: "inline-block", opacity: c01(s * 1.8), transform: tr, filter,
            transformOrigin: "50% 80%" }}>{ch}</span>
        );
      })}
    </span>
  );
};

/** Glossy light sweep across the card once it has landed (needs a position:relative parent). */
export const Shine: React.FC<{ at?: number; radius?: number }> = ({ at = 0.4, radius = 30 }) => {
  const { f, fps, look } = useCard();
  if (!look.shine) return null;
  const x = interpolate(f, [at * fps, (at + 0.65) * fps], [-40, 140], clamp);
  if (x <= -40 || x >= 140) return null;
  return (
    <div style={{ position: "absolute", inset: 0, borderRadius: radius, overflow: "hidden", pointerEvents: "none" }}>
      <div style={{ position: "absolute", top: "-30%", bottom: "-30%", left: `${x}%`, width: "26%",
        transform: "translateX(-50%) skewX(-20deg)",
        background: "linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,0.32), rgba(255,255,255,0))" }} />
    </div>
  );
};

/** Spring value for a child element that starts `delay` seconds after the card (badge pops etc.). */
export const useDelayedSpring = (delay: number, name: SpringName = "bouncy") => {
  const { f, fps } = useCard();
  const g = f - Math.round(delay * fps);
  return g < 0 ? 0 : spring({ frame: g, fps, config: SPRINGS[name] });
};

/** "LEVEL 12" → counts 0 → 12 (first whole number only, up to 6 digits). */
export const CountUp: React.FC<{ text: string; delay?: number; seconds?: number }> = ({ text, delay = 0.15, seconds = 0.7 }) => {
  const { f, fps } = useCard();
  const m = text.match(/\d{1,6}/);
  if (!m || m.index === undefined || /[.,]\d/.test(text.slice(m.index + m[0].length, m.index + m[0].length + 2))) {
    return <>{text}</>;
  }
  const target = parseInt(m[0], 10);
  const v = interpolate(f, [delay * fps, (delay + seconds) * fps], [0, target], { ...clamp, easing: Easing.out(Easing.cubic) });
  const shown = String(Math.round(v)).padStart(m[0].length > 1 && m[0].startsWith("0") ? m[0].length : 1, "0");
  return <>{text.slice(0, m.index)}{shown}{text.slice(m.index + m[0].length)}</>;
};

/** The "wow" moment when a card lands: an outline ring that blasts outward + sparkles flying off. */
export const Burst: React.FC<{ radius?: number; at?: number }> = ({ radius = 34, at = 0.16 }) => {
  const { f, fps, look } = useCard();
  const g = f / fps - at;
  if (g < 0 || g > 0.7) return null;
  const k = g / 0.7;
  const ease = 1 - Math.pow(1 - k, 3);
  const pal = look.pal;
  const colors = [pal.edgeA, pal.edgeB, "#FFFFFF"];
  return (
    <div style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
      <div style={{ position: "absolute", inset: -6, borderRadius: radius, border: `5px solid ${pal.edgeA}`,
        transform: `scale(${1 + ease * 0.22}, ${1 + ease * 0.6})`, opacity: (1 - k) * 0.9,
        boxShadow: `0 0 30px ${pal.glow}` }} />
      {Array.from({ length: 12 }).map((_, i) => {
        const a = (i / 12) * Math.PI * 2 + 0.3;
        const dist = 60 + (i % 3) * 45;
        const size = 14 + (i % 4) * 6;
        return (
          <div key={i} style={{ position: "absolute", left: `${50 + Math.cos(a) * 52}%`, top: `${50 + Math.sin(a) * 60}%`,
            width: size, height: size, background: colors[i % 3], borderRadius: i % 2 ? size : 3,
            transform: `translate(-50%,-50%) translate(${Math.cos(a) * dist * ease}px, ${Math.sin(a) * dist * ease}px) rotate(${45 + k * 180}deg) scale(${1 - k})`,
            opacity: 1 - k * k, boxShadow: `0 0 12px ${colors[i % 3]}` }} />
        );
      })}
    </div>
  );
};

/** Card shell: animated conic gradient border, palette background, inner highlight, coloured glow,
 *  shine sweep and the landing burst. */
export const Frame: React.FC<{ radius?: number; pad?: string; style?: React.CSSProperties; children: React.ReactNode;
  burst?: boolean }> = ({ radius = 34, pad = "26px 34px", style, children, burst = true }) => {
  const { f, fps, look } = useCard();
  const pal = look.pal;
  const ang = (f / fps) * 120;
  const pulse = 0.85 + 0.15 * Math.sin((f / fps) * 4);
  return (
    <div style={{ position: "relative", borderRadius: radius, padding: 4,
      background: `conic-gradient(from ${ang}deg, ${pal.edgeA}, ${pal.edgeB}, #FFFFFF 18%, ${pal.edgeA} 35%, ${pal.edgeB} 70%, ${pal.edgeA})`,
      boxShadow: `0 30px 80px ${pal.glow.replace(/[\d.]+\)$/, (m) => `${(parseFloat(m) * pulse).toFixed(2)})`)}, 0 12px 30px rgba(0,0,0,0.45)`,
      ...style }}>
      <div style={{ position: "relative", borderRadius: radius - 4, padding: pad, overflow: "hidden",
        background: `radial-gradient(120% 90% at 0% 0%, rgba(255,255,255,${pal.dark ? 0.16 : 0.7}), rgba(255,255,255,0) 55%), ${pal.bg}`,
        boxShadow: `inset 0 2px 0 rgba(255,255,255,${pal.dark ? 0.22 : 0.9}), inset 0 -18px 40px rgba(0,0,0,${pal.dark ? 0.25 : 0.05})` }}>
        {children}
        <Shine radius={radius - 4} />
      </div>
      {burst ? <Burst radius={radius} /> : null}
    </div>
  );
};

/** Rounded-square emoji chip in the palette gradient; pops and spins in. */
export const IconChip: React.FC<{ icon: string; size?: number; delay?: number }> = ({ icon, size = 96, delay = 0.12 }) => {
  const { look } = useCard();
  const s = useDelayedSpring(delay, "bouncy");
  const pal = look.pal;
  return (
    <div style={{ width: size, height: size, borderRadius: size * 0.3, flex: "none", display: "flex",
      alignItems: "center", justifyContent: "center",
      background: `linear-gradient(135deg, ${pal.edgeA}, ${pal.edgeB})`,
      boxShadow: `0 10px 26px ${pal.glow}, inset 0 2px 0 rgba(255,255,255,0.55)`,
      transform: `scale(${Math.max(0, s)}) rotate(${(1 - s) * -160}deg)` }}>
      <span style={{ fontFamily: '"Segoe UI Emoji", "Apple Color Emoji", sans-serif', fontSize: size * 0.56, lineHeight: 1,
        filter: "drop-shadow(0 3px 4px rgba(0,0,0,0.35))" }}>{icon}</span>
    </div>
  );
};

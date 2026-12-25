import React from "react";
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import type { Face, Look, Word } from "./types";

const canvas = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
export const css = (f: Face): React.CSSProperties => ({ fontFamily: `"${f.family}"`, fontWeight: f.weight, fontStyle: f.italic ? "italic" : "normal" });
export const width = (s: string, f: Face, size: number, tracking = 0) => {
  if (!canvas) return s.length * size * 0.55;
  canvas.font = `${f.italic ? "italic " : ""}${f.weight} ${size}px "${f.family}"`;
  return canvas.measureText(s).width + tracking * size * s.length;
};
/** Largest size at which `s` stays inside `max` px. */
export const fit = (s: string, f: Face, size: number, max: number, tracking = 0) =>
  Math.min(size, (size * max) / Math.max(1, width(s, f, size, tracking)));

const out = Easing.bezier(0.16, 1, 0.3, 1);
export const useIn = (t: number, len = 0.28) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  return interpolate(f / fps, [t, t + len], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: out });
};
export const enter = (p: number, kind: Look["enter"], size: number): React.CSSProperties => {
  if (kind === "slam") return { opacity: Math.min(1, p * 3), transform: `scale(${1.55 - 0.55 * p})`, filter: `blur(${(1 - p) * 10}px)` };
  if (kind === "rise") return { opacity: p, transform: `translateY(${(1 - p) * size * 0.55}px)` };
  if (kind === "wipe") return { clipPath: `inset(-20% ${(1 - p) * 100}% -30% -5%)`, transform: `translateX(${(1 - p) * -18}px)` };
  return { opacity: p, transform: `translateY(${(1 - p) * 16}px) scale(${0.94 + 0.06 * p})`, filter: `blur(${(1 - p) * 16}px)` };
};
const fillOf = (look: Look, color: string, on: "video" | "bg"): React.CSSProperties => {
  if (look.fill === "metal")
    return { backgroundImage: `linear-gradient(180deg, #fff 12%, ${color} 46%, color-mix(in srgb, ${color} 62%, #000) 52%, #fff 96%)`, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" };
  if (look.fill === "outline" && on === "video") return { color, WebkitTextStroke: "10px #0b0b0f", paintOrder: "stroke fill" };
  return { color };
};

const One: React.FC<{ w: Word; look: Look; size: number; big: boolean; color: string; on: "video" | "bg" }> = ({ w, look, size, big, color, on }) => {
  const p = useIn(w.t - 0.06, big ? 0.32 : 0.24);
  const face = big ? look.big : look.small;
  const s = big && look.upper ? w.text.toUpperCase() : w.text;
  const shadow = on === "video" ? (look.fill === "metal" ? "drop-shadow(0 4px 14px rgba(0,0,0,.75))" : undefined) : undefined;
  return (
    <span className="inline-block" style={{ filter: shadow }}>
      <span className="inline-block whitespace-nowrap" style={{ ...css(face), fontSize: size, letterSpacing: `${big ? look.tracking : -0.02}em`, lineHeight: 1,
        textShadow: on === "video" && look.fill !== "metal" ? "0 2px 6px rgba(0,0,0,.55), 0 6px 28px rgba(0,0,0,.55)" : undefined,
        paddingRight: face.italic ? "0.08em" : 0, ...fillOf(look, color, on), ...enter(p, big ? look.enter : "blur", size) }}>{s}</span>
    </span>
  );
};

/** Kinetic stack: small words, the key word big on its own line, small words after it. */
export const Stack: React.FC<{ words: Word[]; look: Look; size: number; max: number; on: "video" | "bg"; accent?: boolean; align?: number }> = ({ words, look, size, max, on, accent, align = 0 }) => {
  const lines: { big: boolean; words: Word[] }[] = [];
  for (const w of words) {
    const last = lines[lines.length - 1];
    if (last && last.big === !!w.key && !w.key) last.words.push(w);
    else lines.push({ big: !!w.key, words: [w] });
  }
  const ink = on === "bg" ? look.bgInk : look.ink;
  const gap = size * 0.06;
  return (
    <div className="flex flex-col items-center" style={{ gap }}>
      {lines.map((l, i) => {
        const text = l.words.map((w) => (l.big && look.upper ? w.text.toUpperCase() : w.text)).join(" ");
        const face = l.big ? look.big : look.small;
        const s = fit(text, face, l.big ? size : size * look.ratio, max, l.big ? look.tracking : 0);
        const shift = l.big ? 0 : (i === 0 ? -1 : 1) * align * max * 0.12;
        return (
          <div key={i} className="flex items-baseline justify-center" style={{ gap: s * 0.24, transform: `translateX(${shift}px)` }}>
            {l.words.map((w, k) => <One key={k} w={w} look={look} size={s} big={l.big} on={on} color={l.big && accent ? look.accent : ink} />)}
          </div>
        );
      })}
    </div>
  );
};

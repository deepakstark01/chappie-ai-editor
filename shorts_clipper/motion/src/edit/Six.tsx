import React from "react";
import { Easing, interpolate } from "remotion";
import "./six.css";

/** The captions of the owner's six reference videos (D:\chappie_references), one style per video, short and long. kit.py says whose turn it is. */
export type SixWord = { text: string; t: number; strong?: boolean };
export type SixStyle = "pill" | "plain" | "red" | "metal" | "tight" | "serif";
export const SIX_FONTS = ["Six Thin", "Six Sans", "Six Bold", "Six Black", "Six Mont", "Six Mont Bold", "Six Wide", "Six Serif", "Six Script"];

const c = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const soft = Easing.bezier(0.16, 1, 0.3, 1);
const pen = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
const wide = (s: string, font: string, track = 0) => {
  if (!pen) return s.length * 0.6;
  pen.font = `100px "${font}"`;
  return pen.measureText(s).width / 100 + s.length * track;
};
const SHADE = "0 0 3px rgba(0,0,0,.7), 0 3px 8px rgba(0,0,0,.75), 0 6px 26px rgba(0,0,0,.7)";
const dark = { textShadow: "0 0 4px rgba(0,0,0,.95), 0 2px 6px rgba(0,0,0,.9), 0 4px 18px rgba(0,0,0,.85), 0 0 46px rgba(0,0,0,.6)" }; // thin letters over pale clothes
const up = (s: string) => s.toUpperCase();
type Row = { words: SixWord[]; font: string; size: number; track?: number; upper?: boolean; style?: React.CSSProperties; shift?: string };

/** Words shown together in the styles where they replace each other. */
const chunks = (words: SixWord[], most: number, enough: number, room: number): SixWord[][] => {
  const out: SixWord[][] = [];
  for (const w of words) {
    const g = out[out.length - 1];
    const has = g ? g.map((x) => x.text).join(" ").length : 0;
    if (g && g.length < most && has < enough && has + w.text.length < room) g.push(w);
    else out.push([w]);
  }
  return out;
};

export const Six: React.FC<{ style: SixStyle; words: SixWord[]; now: number; n: number; width: number; k?: number; accent?: string; lead?: number }> = ({ style, words, now, n, width, k = 1, accent, lead = 0 }) => {
  const a = words.findIndex((w) => w.strong);
  const last = words.length - 1 - [...words].reverse().findIndex((w) => w.strong);
  const before = a < 0 ? words : words.slice(0, a), key = a < 0 ? [] : words.slice(a, last + 1), after = a < 0 ? [] : words.slice(last + 1);
  const age = (w: SixWord) => now - w.t + lead;
  const p = (w: SixWord, d: number) => interpolate(age(w), [0, d], [0, 1], { ...c, easing: soft });

  /** A line of words; `come` is how one word arrives. Lines too wide for the picture get smaller. */
  const line = (r: Row, i: number, come: (w: SixWord) => React.CSSProperties, each?: (w: SixWord, text: string) => React.ReactNode) => {
    if (!r.words.length) return null;
    const say = (w: SixWord) => (r.upper ? up(w.text) : w.text);
    const size = Math.min(r.size * k, width / Math.max(0.1, wide(r.words.map(say).join(" "), r.font, r.track) + 0.1));
    return (
      <div key={i} style={{ display: "flex", whiteSpace: "nowrap", alignItems: "baseline", fontFamily: `"${r.font}"`, fontSize: size, lineHeight: 1.04, letterSpacing: `${r.track ?? 0}em`, columnGap: "0.24em", wordSpacing: "0.1em", color: "#fff", textShadow: SHADE, alignSelf: r.shift, ...r.style }}>
        {r.words.map((w, j) => <span key={j} style={{ display: "inline-block", ...come(w) }}>{each ? each(w, say(w)) : say(w)}</span>)}
      </div>
    );
  };
  const box = (kids: React.ReactNode, align = "center", gap = 0) => <div style={{ display: "flex", flexDirection: "column", alignItems: align, justifyContent: "center", rowGap: gap * k }}>{kids}</div>;
  const blur = (d: number, far: number) => (w: SixWord): React.CSSProperties => { const u = p(w, d); return { opacity: age(w) < 0 ? 0 : 0.15 + 0.85 * u, filter: u < 0.97 ? `blur(${(1 - u) * far * k}px)` : undefined, transform: `translateY(${(1 - u) * 10 * k}px)` }; };
  const cut = (w: SixWord): React.CSSProperties => ({ opacity: age(w) >= 0 ? 1 : 0 });
  const running = (list: SixWord[][]) => [...list].reverse().find((g) => age(g[0]) >= 0);

  if (style === "pill") { // small black capitals in a white pill, two words at a time; now and then the word that counts, big and glowing
    const punch = key.length > 0 && n % 3 === 1;
    const pill = (g: SixWord[] | undefined) => g && <div style={{ background: "#fff", color: "#08080a", fontFamily: '"Six Mont"', fontSize: Math.min(47 * k, width / (wide(up(g.map((w) => w.text).join(" ")), "Six Mont") + 0.9)), lineHeight: 1, padding: "0.27em 0.42em 0.29em", borderRadius: "0.36em", whiteSpace: "nowrap", boxShadow: "0 6px 22px rgba(0,0,0,.4)" }}>{up(g.map((w) => w.text).join(" "))}</div>;
    if (!punch) return box(pill(running(chunks(words, 2, 11, 17))));
    if (age(key[0]) < 0) return box(pill(running(chunks(before, 2, 11, 17))));
    return box(<>
      {line({ words: key, font: "Six Mont", size: 138, track: -0.02, upper: true, style: { textShadow: "0 0 18px rgba(255,255,255,.75), 0 4px 10px rgba(0,0,0,.55), 0 8px 34px rgba(0,0,0,.75)" } }, 0,
        (w) => { const u = p(w, 0.26); return { opacity: age(w) < 0 ? 0 : 1, transform: `translateX(${(1 - u) * 420 * k}px)`, filter: u < 0.97 ? `blur(${(1 - u) * 20 * k}px)` : undefined }; })}
      {pill(running(chunks(after, 2, 11, 17)))}
    </>, "center", 14);
  }
  if (style === "plain") { // one or two quiet words; now and then a bold line between two thin ones
    if (key.length && before.length && n % 3 === 2)
      return box(<>
        {line({ words: before, font: "Six Thin", size: 76, track: -0.01, style: dark }, 0, blur(0.2, 10))}
        {line({ words: key, font: "Six Bold", size: 100, track: -0.02, style: dark }, 1, blur(0.2, 10))}
        {line({ words: after, font: "Six Thin", size: 76, track: -0.01, style: dark, shift: "flex-end" }, 2, blur(0.2, 10))}
      </>, "flex-start");
    const g = running(chunks(words, 2, 5, 14));
    return box(g && line({ words: g, font: "Six Sans", size: 84, track: -0.01, style: dark }, 0, (w) => ({ ...cut(w), filter: age(g[0]) < 0.07 ? `blur(${3 * k}px)` : undefined })));
  }
  if (style === "red") { // one small word at a time; now and then two lines in red that stay
    if (key.length && n % 3 === 1) {
      const red = accent ?? "#ff2a30";
      const hard = { color: red, textShadow: "0 0 2px rgba(0,0,0,.9), 0 3px 8px rgba(0,0,0,.85), 0 0 34px rgba(0,0,0,.8)" };
      const slam = (w: SixWord): React.CSSProperties => { const u = p(w, 0.2); return { opacity: age(w) < 0 ? 0 : 1, transform: `translateY(${(1 - u) * 46 * k}px) scale(${1.18 - 0.18 * u})`, filter: u < 0.97 ? `blur(${(1 - u) * 9 * k}px)` : undefined }; };
      return box(<>
        {line({ words: before, font: "Six Mont Bold", size: 74, upper: true, style: hard }, 0, slam)}
        {line({ words: key, font: "Six Mont", size: 146, track: -0.02, upper: true, style: hard }, 1, slam)}
        {line({ words: after, font: "Six Mont Bold", size: 54, upper: true }, 2, cut)}
      </>);
    }
    const g = running(chunks(words, 3, 4, 9));
    return box(g && line({ words: g, font: "Six Mont Bold", size: 60, upper: true }, 0, cut));
  }
  if (style === "metal") { // slanted serif around a heavy word of metal, letter by letter
    const hot = accent ?? "#ff7a0f";
    const orange = n % 2 === 1;
    const letters = (d: number, paint?: string) => (w: SixWord, text: string) => [...text].map((x, i) => {
      const u = interpolate(age(w) - i * d, [0, 0.22], [0, 1], { ...c, easing: soft });
      return <span key={i} style={{ display: "inline-block", opacity: u, transform: `translateY(${(1 - u) * 0.45}em)`, ...(paint ? { backgroundImage: paint, WebkitBackgroundClip: "text", backgroundClip: "text", WebkitTextFillColor: "transparent", padding: "0 0.03em", margin: "0 -0.03em" } : {}) }}>{x === " " ? "\u00a0" : x}</span>;
    });
    const metal = orange ? `linear-gradient(180deg, #ffa24d 12%, ${hot} 46%, #d65200 62%, ${hot} 90%)` : "linear-gradient(180deg, #ffffff 14%, #f4f1ec 42%, #a9a39b 60%, #ffe3bd 92%)";
    const small: Partial<Row> = { font: "Six Serif", size: 92, track: -0.01, style: dark };
    const none = () => ({});
    return box(<>
      {line({ words: before, ...small } as Row, 0, none, letters(0.02))}
      {line({ words: key, font: "Six Black", size: 150, track: -0.035, upper: true, style: { textShadow: "none", filter: "drop-shadow(0 2px 2px rgba(0,0,0,.6)) drop-shadow(0 8px 18px rgba(0,0,0,.65))", lineHeight: 0.98 } }, 1, none, letters(0.025, metal))}
      {line({ words: after, ...small, style: orange ? dark : { ...dark, color: accent ?? "#ffa14a" } } as Row, 2, none, letters(0.02))}
    </>);
  }
  if (style === "tight") { // letters close together: small line, big word, small line to the right; every word comes out of a blur
    const come = blur(0.34, 16);
    if (!key.length) return box(line({ words, font: "Six Bold", size: 74, track: -0.05 }, 0, come));
    return box(<>
      {line({ words: before, font: "Six Bold", size: 66, track: -0.05, shift: "flex-start" }, 0, come)}
      {line({ words: key, font: "Six Bold", size: 142, track: -0.06, style: { lineHeight: 0.92 } }, 1, come)}
      {line({ words: after, font: "Six Bold", size: 66, track: -0.05, shift: before.length ? "flex-end" : "center" }, 2, come)}
    </>);
  }
  // "serif": a fine slanted line with wide capitals under it, heavy and light in turns, sliding in from the right
  const slide = (w: SixWord): React.CSSProperties => { const u = p(w, 0.36); return { opacity: u, transform: `translateX(${(1 - u) * 90 * k}px)` }; };
  if (!key.length) return box(line({ words, font: "Six Script", size: 78, style: dark }, 0, slide));
  const light = n % 2 === 1;
  return box(<>
    {line({ words: before, font: "Six Script", size: 70, style: dark }, 0, slide)}
    {line({ words: key, font: light ? "Six Sans" : "Six Wide", size: light ? 124 : 116, track: light ? 0.01 : 0, upper: true }, 1, slide)}
    {line({ words: after, font: "Six Script", size: 70, style: dark, shift: "flex-end" }, 2, slide)}
  </>, "flex-start");
};

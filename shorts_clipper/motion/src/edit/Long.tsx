import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { icons } from "lucide-react";
import { Html, useFonts, type Node } from "./Html";
import { Six, type SixStyle } from "./Six";

type Word = { text: string; t: number; strong?: boolean };
export type Type = {
  layout: "block" | "inline" | "giant" | "echo" | "bar"; paint: "plain" | "accent" | "box" | "outline" | "gradient"; align: "left" | "center";
  move: "rise" | "slam" | "blur" | "slide" | "wipe"; font: string; second: string; accent: string; words: Word[]; cards: { src: string; name: string }[]; icon?: string; fact?: FactData;
};
const WEIGHT: Record<string, number> = { "Archivo Black": 400, Montserrat: 900, Poppins: 800, Outfit: 800, Sora: 800, "Space Grotesk": 700, "Inter Tight": 800, Anton: 400, Kanit: 800, "Instrument Serif": 400, "Playfair Display": 600, Kalam: 700 };
const ITALIC = ["Kanit", "Instrument Serif", "Playfair Display"];
const LOW = ["Instrument Serif", "Playfair Display"]; // elegant small words stay in small letters
const c = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const pen = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
const wide = (s: string, font: string) => {
  if (!pen) return s.length * 60;
  pen.font = `${ITALIC.includes(font) ? "italic " : ""}${WEIGHT[font]} 100px "${font}"`;
  return pen.measureText(s).width;
};
/** Where the words may stand, in pixels of the 1920 x 1080 picture. */
const AREA: Record<string, [number, number, number, number]> = { side: [96, 250, 620, 560], words: [330, 800, 1260, 200], wide_over: [210, 170, 1500, 740], wide_full: [210, 170, 1500, 740], cards: [210, 735, 1500, 235],
  people: [210, 700, 1500, 250], clip: [210, 770, 1500, 230], number: [260, 690, 1400, 300] };

type FactData = { name: string; on: string[]; to?: number; from?: number; unit?: string; big?: string; label: string; note?: string; bars?: [string, number, string][]; rows?: [string, number, string][]; date: string };
/** A small card of data left of the speaker: name and platforms, one big number that counts up, a little graph, the date. */
const Fact: React.FC<{ x: FactData; font: string; accent: string; d: number }> = ({ x, font, accent, d }) => {
  const now = useCurrentFrame() / 30;
  const at = (t: number, len = 0.45) => interpolate(now - t, [0, len], [0, 1], { ...c, easing: Easing.bezier(0.16, 1, 0.3, 1) });
  const go = interpolate(now, [d - 0.3, d - 0.03], [0, 1], { ...c, easing: Easing.in(Easing.quad) });
  const W = 660, inner = W - 88;
  const v = x.to === undefined ? 0 : (x.from ?? 0) + (x.to - (x.from ?? 0)) * interpolate(now, [0.55, 1.75], [0, 1], { ...c, easing: Easing.out(Easing.cubic) });
  const big = x.big ?? `${x.to! % 1 ? v.toFixed(1) : Math.round(v)}${x.unit ?? ""}`;
  const last = x.big ?? `${x.to}${x.unit ?? ""}`;
  const size = Math.min(170, (inner * 88) / wide(last, font)); // digits of equal width need a little more room
  const title = Math.min(50, (inner * 100) / wide(x.name, "Inter Tight"));
  const sans: React.CSSProperties = { fontFamily: '"Inter Tight"', color: "#fff" };
  const top = Math.max(...(x.bars ?? x.rows ?? [["", 1, ""]]).map((b) => b[1] as number));
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ background: "linear-gradient(90deg, rgba(0,0,0,.6), rgba(0,0,0,.25) 40%, transparent 58%)", opacity: at(0) * (1 - go) }} />
      <div style={{ position: "absolute", left: 84, top: 96, width: W, height: 650, display: "flex", alignItems: "center" }}>
        <div style={{ width: W, padding: "36px 44px 34px", boxSizing: "border-box", borderRadius: 34, background: "rgba(13,14,20,.86)", border: "1.5px solid rgba(255,255,255,.14)", boxShadow: "0 40px 100px rgba(0,0,0,.55)",
          opacity: at(0) * (1 - go), transform: `translateX(${(at(0) - 1) * 120 - go * 90}px)` }}>
          <div style={{ width: 74 * at(0.15), height: 7, borderRadius: 4, background: accent, marginBottom: 18 }} />
          <div style={{ ...sans, fontWeight: 800, fontSize: title, lineHeight: 1.1, whiteSpace: "nowrap" }}>{x.name}</div>
          <div style={{ display: "flex", gap: 10, marginTop: 16 }}>
            {x.on.map((p, i) => (
              <span key={p} style={{ ...sans, fontWeight: 500, fontSize: 24, padding: "5px 16px", borderRadius: 99, background: "rgba(255,255,255,.12)", opacity: at(0.25 + i * 0.08), transform: `translateY(${(1 - at(0.25 + i * 0.08)) * 16}px)` }}>{p}</span>
            ))}
          </div>
          <div style={{ fontFamily: `"${font}"`, fontStyle: ITALIC.includes(font) ? "italic" : "normal", fontWeight: WEIGHT[font], fontSize: size, lineHeight: 1.05, color: accent, marginTop: 20, fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap",
            opacity: at(0.5), transform: `scale(${0.85 + 0.15 * at(0.5)})`, transformOrigin: "0 60%" }}>{big}</div>
          <div style={{ display: "flex", alignItems: "center", gap: 14, opacity: at(0.7) }}>
            <span style={{ ...sans, fontWeight: 500, fontSize: 32, color: "rgba(255,255,255,.86)" }}>{x.label}</span>
            {x.note && <span style={{ ...sans, fontWeight: 800, fontSize: 21, padding: "4px 13px", borderRadius: 9, background: "rgba(255,255,255,.16)" }}>{x.note}</span>}
          </div>
          {x.bars && (
            <div style={{ display: "flex", gap: 22, alignItems: "flex-end", height: 176, marginTop: 24 }}>
              {x.bars.map(([l, n, s], i) => (
                <div key={l} style={{ flex: 1, textAlign: "center" }}>
                  <div style={{ ...sans, fontWeight: 800, fontSize: 25, opacity: at(1.5 + i * 0.22) }}>{s}</div>
                  <div style={{ height: 96 * (n / top) * at(1.2 + i * 0.22, 0.6), borderRadius: "10px 10px 3px 3px", background: i === x.bars!.length - 1 ? accent : "rgba(255,255,255,.34)", margin: "6px 0 8px" }} />
                  <div style={{ ...sans, fontWeight: 500, fontSize: 22, color: "rgba(255,255,255,.72)", opacity: at(1.2 + i * 0.22) }}>{l}</div>
                </div>
              ))}
            </div>
          )}
          {x.rows && (
            <div style={{ marginTop: 24 }}>
              {x.rows.map(([l, n, s], i) => (
                <div key={l} style={{ marginBottom: 14, opacity: at(1.2 + i * 0.25) }}>
                  <div style={{ ...sans, display: "flex", justifyContent: "space-between", fontWeight: 800, fontSize: 25, marginBottom: 6 }}><span style={{ fontWeight: 500 }}>{l}</span><span>{s}</span></div>
                  <div style={{ height: 14, borderRadius: 7, background: "rgba(255,255,255,.14)" }}>
                    <div style={{ height: 14, borderRadius: 7, width: `${(n / (x.rows!.every((r) => r[2].endsWith("%")) ? 100 : top)) * 100 * at(1.25 + i * 0.25, 0.8)}%`, background: n === top ? accent : "rgba(255,255,255,.45)" }} />
                  </div>
                </div>
              ))}
            </div>
          )}
          <div style={{ ...sans, display: "flex", alignItems: "center", gap: 12, marginTop: 20, paddingTop: 18, borderTop: "1.5px solid rgba(255,255,255,.13)", fontWeight: 800, fontSize: 28, opacity: at(1.9) }}>
            <icons.CalendarDays size={32} color={accent} strokeWidth={2.4} />{x.date}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

/** The words of one moment. The model chooses words, strong word, layout, paint and movement; every size is measured, so all of it always fits. */
export const Long: React.FC<{ type: Type; d: number; mode: string }> = ({ type: p, d, mode }) => {
  const now = useCurrentFrame() / 30;
  if (!useFonts()) return null;
  if (p.fact) return <Fact x={p.fact} font={p.font} accent={p.accent} d={d} />;
  const [X, Y, W, H] = AREA[mode];
  const come = interpolate(now, [0, 0.25], [0, 1], c), go = interpolate(now, [d - 0.22, d - 0.02], [0, 1], { ...c, easing: Easing.in(Easing.quad) });
  const say = (w: Word) => (LOW.includes(p.second) && !w.strong ? w.text.toLowerCase() : w.text.toUpperCase());
  const F = (w: Word) => (w.strong ? p.font : p.second);

  // lines: the strong words together, what is said before and after them on its own lines
  const inline = p.layout === "inline" || mode === "words" || mode === "number";
  const lines: Word[][] = [];
  if (inline) lines.push(p.words);
  else p.words.forEach((w) => { const l = lines[lines.length - 1]; if (l && !!l[0].strong === !!w.strong && (!w.strong || p.layout === "bar")) l.push(w); else lines.push([w]); });
  const SMALL = inline ? 0.62 : p.layout === "giant" ? 0.24 : 0.36;
  const natural = lines.map((l) => l.reduce((s, w, i) => s + wide(say(w), F(w)) * (w.strong ? 1 : SMALL) + (i ? 26 * (w.strong ? 1 : SMALL) : 0), 0));
  const pad = p.paint === "box" ? 0.36 : 0;
  const strongest = Math.max(...lines.map((l, i) => (l.some((w) => w.strong) ? natural[i] : 0)), 1);
  const max = mode === "words" ? 128 : mode === "side" ? 190 : mode === "number" ? 260 : mode === "people" || mode === "clip" ? 170 : mode === "cards" ? 170 : p.layout === "giant" ? 430 : 300;
  // block: every strong line is as wide as the widest one; otherwise one size for all
  let sizes = lines.map((l, i) => (p.layout === "block" && !inline && l.some((w) => w.strong) ? Math.min(max, (W / (natural[i] / 100 + pad))) : Math.min(max, W / (Math.max(strongest, natural[i]) / 100 + pad))));
  if (!(p.layout === "block")) sizes = sizes.map(() => Math.min(...sizes));
  const strongSize = Math.min(...lines.map((l, i) => (l.some((w) => w.strong) ? sizes[i] : 1e9)));
  sizes = sizes.map((s, i) => (lines[i].some((w) => w.strong) ? s : Math.min(s, strongSize)));
  const tall = lines.map((l, i) => sizes[i] * (l.some((w) => w.strong) ? (p.paint === "box" ? 1.24 : 1.0) : SMALL * 1.35)).reduce((a, b) => a + b, 0);
  const k = Math.min(1, (H - (p.icon ? (mode === "side" ? 154 : 192) : 0)) / tall);

  const enter = (w: Word): React.CSSProperties => {
    const u = interpolate(now - w.t, [0, w.strong ? 0.32 : 0.24], [0, 1], { ...c, easing: Easing.bezier(0.16, 1, 0.3, 1) });
    const m = { rise: `translateY(${(1 - u) * 60}%)`, slam: `scale(${1 + (1 - u) * 0.7})`, blur: `scale(${0.94 + 0.06 * u})`, slide: `translateX(${(u - 1) * 60}px)`, wipe: "none" }[p.move];
    return { opacity: p.move === "wipe" ? 1 : u, transform: m, filter: p.move === "blur" && u < 0.99 ? `blur(${(1 - u) * 18}px)` : undefined, clipPath: p.move === "wipe" ? `inset(-20% ${(1 - u) * 104}% -20% -4%)` : undefined };
  };
  const paint = (w: Word): React.CSSProperties => {
    if (!w.strong) return { color: "#fff" };
    if (p.paint === "accent") return { color: p.accent };
    if (p.paint === "outline") return { color: "transparent", WebkitTextStroke: `${mode === "words" ? 3 : 5}px ${p.accent}`, paintOrder: "stroke" };
    if (p.paint === "gradient") return { backgroundImage: `linear-gradient(180deg, #fff 20%, ${p.accent} 95%)`, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" };
    if (p.paint === "box") return { background: p.accent, color: "#0b0b0e", padding: "0.06em 0.18em", borderRadius: "0.08em" };
    return { color: "#fff" };
  };
  const shade = p.paint === "gradient" || p.paint === "outline" ? undefined : "0 6px 30px rgba(0,0,0,.55)";
  const mid = mode === "side" ? "flex-start" : p.align === "left" && (mode === "wide_over" || mode === "wide_full") ? "flex-start" : "center";
  const text = lines.map((l, i) => (
    <div key={i} style={{ display: "flex", alignItems: "baseline", justifyContent: mid, gap: 0.26 * sizes[i] * k * (l.some((w) => w.strong) && !inline ? 1 : SMALL), whiteSpace: "nowrap", position: "relative" }}>
      {l.map((w, j) => {
        const size = sizes[i] * k * (w.strong ? 1 : SMALL);
        const base: React.CSSProperties = { display: "inline-block", fontFamily: `"${F(w)}"`, fontStyle: ITALIC.includes(F(w)) ? "italic" : "normal", fontWeight: WEIGHT[F(w)], fontSize: size, lineHeight: w.strong ? 1.0 : 1.35 };
        return (
          <span key={j} style={{ position: "relative", display: "inline-block" }}>
            {p.layout === "echo" && w.strong && [1, 2].map((n) => (
              <span key={n} style={{ ...base, position: "absolute", left: 0, top: 0, color: "transparent", WebkitTextStroke: "2px rgba(255,255,255,.55)", opacity: interpolate(now - w.t, [0.15, 0.5], [0, 0.65 / n], c),
                transform: `translateY(${n * 26 * interpolate(now - w.t, [0.15, 0.6], [0, 1], { ...c, easing: Easing.out(Easing.cubic) })}%)` }}>{say(w)}</span>
            ))}
            <span style={{ ...base, ...paint(w), textShadow: w.strong && p.paint === "box" ? undefined : w.strong ? shade : "0 3px 14px rgba(0,0,0,.7)", ...enter(w) }}>{say(w)}</span>
          </span>
        );
      })}
    </div>
  ));
  const first = Math.min(...p.words.map((w) => w.t));
  const veil = mode === "side" ? "linear-gradient(90deg, rgba(0,0,0,.8), rgba(0,0,0,.5) 34%, transparent 60%)" : mode === "words" || mode === "clip" || mode === "number" ? "linear-gradient(0deg, rgba(0,0,0,.72), transparent 40%)" : "none";
  const n = p.cards.length, cw = n === 1 ? 960 : n === 2 ? 730 : 560;
  const Icon = p.icon ? icons[p.icon as keyof typeof icons] : undefined;
  const iu = interpolate(now, [0.05, 0.5], [0, 1], { ...c, easing: Easing.bezier(0.34, 1.56, 0.64, 1) });
  // most of a crowd lights up, one after the other
  const crowd = mode === "people" ? Array.from({ length: 52 }, (_, i) => {
    const row = Math.floor(i / 13), col = i % 13, on = (i * 7) % 52 < 43;
    const v = interpolate(now - 0.03 * (col + row * 2), [0.05, 0.35], [0, 1], { ...c, easing: Easing.out(Easing.cubic) });
    const lit = on ? interpolate(now - 0.35 - 0.018 * ((i * 7) % 52), [0, 0.2], [0, 1], c) : 0;
    const P = icons.UserRound;
    return (
      <div key={i} style={{ position: "relative", width: 104, height: 118, opacity: v, transform: `translateY(${(1 - v) * 40 - lit * 5}px)` }}>
        <P size={96} strokeWidth={2.1} color="rgba(255,255,255,.38)" style={{ position: "absolute", left: 4, top: 8 }} />
        <P size={96} strokeWidth={2.1} color={p.accent} fill={p.accent} style={{ position: "absolute", left: 4, top: 8, opacity: lit }} />
      </div>
    );
  }) : null;
  return (
    <AbsoluteFill style={{ opacity: come * (1 - go), overflow: "hidden" }}>
      <AbsoluteFill style={{ background: veil }} />
      <AbsoluteFill style={{ transform: `scale(${1 + 0.025 * (now / d) + 0.05 * go})` }}>
        {n > 0 && (
          <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: 730, display: "flex", gap: 44, alignItems: "center", justifyContent: "center" }}>
            {p.cards.map((x, i) => {
              const u = interpolate(now - i * 0.16, [0, 0.45], [0, 1], { ...c, easing: Easing.bezier(0.16, 1, 0.3, 1) });
              return (
                <div key={i} style={{ width: cw, opacity: u, transform: `translateY(${(1 - u) * 160}px) rotate(${n === 1 ? 0 : (i - (n - 1) / 2) * 2.2}deg)` }}>
                  <div style={{ width: cw, height: (cw * 9) / 16, borderRadius: 26, overflow: "hidden", border: "3px solid rgba(255,255,255,.85)", boxShadow: "0 40px 90px rgba(0,0,0,.65)" }}>
                    <Img src={staticFile(x.src)} style={{ width: "100%", height: "100%", objectFit: "cover", transform: `scale(${1.04 + 0.07 * (now / d)})` }} />
                  </div>
                  <div style={{ marginTop: 18, textAlign: "center", fontFamily: '"Inter Tight"', fontWeight: 800, fontSize: 34, color: "#fff", textShadow: "0 3px 12px rgba(0,0,0,.8)" }}>{x.name}</div>
                </div>
              );
            })}
          </div>
        )}
        {crowd && <div style={{ position: "absolute", left: 246, top: 150, width: 1428, display: "flex", flexWrap: "wrap", gap: "14px 6px", justifyContent: "center" }}>{crowd}</div>}
        <div style={{ position: "absolute", left: X, top: Y, width: W, height: H, display: "flex", flexDirection: "column", justifyContent: "center", alignItems: mid }}>
          {Icon && (
            <div style={{ marginBottom: 22, transform: `scale(${iu}) rotate(${(1 - iu) * -25 + Math.sin(now * 2.4) * 2}deg)`, width: mode === "side" ? 132 : 170, height: mode === "side" ? 132 : 170, borderRadius: 36, background: p.accent,
              display: "flex", alignItems: "center", justifyContent: "center", boxShadow: "0 18px 50px rgba(0,0,0,.45)" }}>
              <Icon size={mode === "side" ? 84 : 108} strokeWidth={2.3} color="#0b0b0e" />
            </div>
          )}
          {p.layout === "bar" && mode !== "words" && (
            <div style={{ width: 150, height: 10, borderRadius: 5, background: p.accent, marginBottom: 24, transformOrigin: mid === "center" ? "50% 50%" : "0 50%", transform: `scaleX(${interpolate(now - first, [0, 0.4], [0, 1], { ...c, easing: Easing.out(Easing.cubic) })})` }} />
          )}
          {text}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

type Cap = { t0: number; t1: number; n: number; words: Word[]; tree?: Node };
/** The running captions, a strip of 1920 x 300: a few words at a time, one of them strong, each coming when it is spoken. */
export const Caps: React.FC<{ caps: Cap[]; look: { six?: string; accent?: string; looks: string[]; font: string; second: string; accents: string[] } }> = ({ caps, look }) => {
  const now = useCurrentFrame() / 30;
  if (!useFonts()) return null;
  const g = caps.find((x) => now >= x.t0 && now < x.t1);
  if (!g) return null;
  if (g.tree) return <div style={{ opacity: interpolate(now, [g.t1 - 0.1, g.t1], [1, 0], c) }}><Html root={g.tree} t0={0} w={960} h={150} k={2} /></div>; // a design of its own (design.py, kit.py)
  if (look.six) return (
    <AbsoluteFill style={{ display: "flex", alignItems: "center", justifyContent: "center", opacity: interpolate(now, [g.t1 - 0.06, g.t1], [1, 0], c) }}>
      <Six style={look.six as SixStyle} words={g.words} now={now} n={g.n} width={1400} k={0.88} accent={look.accent} />
    </AbsoluteFill>
  );
  const kind = look.looks[Math.floor(g.n / 3) % 2], accent = look.accents[Math.floor(g.n / 6) % 2];
  const firstS = g.words.findIndex((w) => w.strong), lastS = g.words.length - 1 - [...g.words].reverse().findIndex((w) => w.strong);
  // two lines only where the order of the words stays as it is spoken
  const stack = kind === "stack" && g.words.length > 2 && firstS >= 0 && (firstS === 0 || lastS === g.words.length - 1);
  const S = 58, B = stack ? 108 : 84;
  const lines: Word[][] = !stack ? [g.words] : firstS === 0 ? [g.words.slice(0, lastS + 1), g.words.slice(lastS + 1)].filter((l) => l.length) : [g.words.slice(0, firstS), g.words.slice(firstS)];
  const sum = Math.max(...lines.map((l) => l.reduce((s, w) => s + (wide(w.strong ? w.text.toUpperCase() : w.text, w.strong ? look.font : look.second) / 100) * (w.strong ? B : S) + 26, 0)));
  const k = Math.min(1, 1500 / sum);
  return (
    <AbsoluteFill style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center" }}>
      {lines.map((l, i) => (
        <div key={i} style={{ display: "flex", alignItems: "baseline", gap: 18 * k, whiteSpace: "nowrap" }}>
          {l.map((w, j) => {
            const u = interpolate(now - w.t, [0, 0.16], [0, 1], { ...c, easing: Easing.bezier(0.16, 1, 0.3, 1) });
            const f = w.strong ? look.font : look.second;
            const box = kind === "box" && w.strong;
            return (
              <span key={j} style={{ position: "relative", display: "inline-block", fontFamily: `"${f}"`, fontWeight: WEIGHT[f], fontStyle: ITALIC.includes(f) ? "italic" : "normal", fontSize: (w.strong ? B : S) * k, lineHeight: 1.12,
                color: box ? "#0b0b0e" : w.strong ? accent : "#fff", background: box ? accent : undefined, padding: box ? "0 0.2em" : undefined, borderRadius: 14, opacity: u,
                transform: `translateY(${(1 - u) * 22}px) scale(${w.strong ? 0.86 + 0.14 * u : 1})`, textShadow: box ? undefined : "0 0 3px rgba(0,0,0,.9), 0 4px 18px rgba(0,0,0,.85)" }}>
                {w.strong ? w.text.toUpperCase() : w.text}
                {kind === "under" && w.strong && <span style={{ position: "absolute", left: 0, bottom: -6, height: 9, borderRadius: 5, background: "#fff", width: `${interpolate(now - w.t, [0.08, 0.35], [0, 100], c)}%` }} />}
              </span>
            );
          })}
        </div>
      ))}
    </AbsoluteFill>
  );
};

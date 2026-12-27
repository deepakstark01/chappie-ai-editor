import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame } from "remotion";
import { icons } from "lucide-react";
import { useFonts } from "./Html";

/** Parts of info cards for shorts and long videos. kit.py fills them; the model chooses which parts go together. Every size is measured, so all of it always fits. */
export type KitItem = { label: string; value?: string; share?: number; icon?: string; obj?: string; img?: string; t: number; low?: boolean };
/** Where a card stands when it is not docked: canvas, corner, size and turn; "hole" shows the speaker through a full sheet, "boxes" are loose cards. kit.py measures it so that no face is covered. */
export type KitSpot = { cw: number; ch: number; x: number; y: number; s: number; turn?: number; lean?: number; from?: "left" | "right" | "up" | "down"; hole?: [number, number, number, number]; boxes?: [number, number, number, number][] };
export type KitData = {
  spot?: KitSpot;
  d: number; w: number; h: number; top: number; place: "top" | "side" | "full"; scale: number; layout: string; title: string; note?: string; items: KitItem[]; obj?: string;
  skin: string; head: string; move: string; flip?: boolean; bg: string; ink: string; accent: string; accent2: string; font: string;
};
const c = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const WEIGHT: Record<string, number> = { "Archivo Black": 400, Montserrat: 900, Poppins: 800, Outfit: 800, Sora: 800, "Space Grotesk": 700, "Inter Tight": 800, Anton: 400, Kanit: 800, "Instrument Serif": 400, "Playfair Display": 600,
  Bangers: 400, "Luckiest Guy": 400, "Bebas Neue": 400, "Permanent Marker": 400, Kalam: 700, "Baloo 2": 600 };
const ITALIC = ["Kanit", "Instrument Serif", "Playfair Display"];
const pen = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
const wide = (s: string, font: string) => { if (!pen) return s.length * 60; pen.font = `${ITALIC.includes(font) ? "italic " : ""}${WEIGHT[font] ?? 700} 100px "${font}"`; return pen.measureText(s).width; };
const design = (col: string) => { const v = [1, 3, 5].map((i) => parseInt(col.slice(i, i + 2), 16) / 255); return 0.299 * v[0] + 0.587 * v[1] + 0.114 * v[2] > 0.55 ? "#14151b" : "#ffffff"; }; // letters on the accent colour
const out = Easing.bezier(0.16, 1, 0.3, 1);

export const Kit: React.FC<KitData> = (p) => {
  const f = useCurrentFrame(), now = f / 30;
  if (!useFonts()) return null;
  const W = 1080, H = p.h, PAD = 60, IW = W - 2 * PAD, n = p.items.length;
  const hand = p.skin === "chalk", bold = p.skin === "bold", paper = p.skin === "paper";
  const font = hand ? "Kalam" : p.font, body = hand || paper ? "Kalam" : "Inter Tight";
  const bg = hand ? "#18211d" : p.bg, ink = hand ? "#f4f6ef" : p.ink, hot = p.accent;
  const mix = (col: string, k: number) => `color-mix(in srgb, ${col} ${k}%, transparent)`;
  const F: React.CSSProperties = { fontFamily: `"${font}"`, fontWeight: WEIGHT[font] ?? 700, fontStyle: ITALIC.includes(font) ? "italic" : "normal" };
  const B: React.CSSProperties = { fontFamily: `"${body}"`, fontWeight: body === "Kalam" ? 700 : 800 };
  const fit = (s: string, max: number, room: number, fam = font) => Math.min(max, (room * 95) / Math.max(1, wide(s, fam)));
  const at = (t: number, len = 0.5) => interpolate(now - t, [0, len], [0, 1], { ...c, easing: out });
  const pop = (t: number) => spring({ frame: f - Math.round(t * 30), fps: 30, config: { damping: 14, stiffness: 170, mass: 0.7 } });
  const enter = (t: number, i = 0): React.CSSProperties => {
    const u = at(t), k = 1 - u;
    const m: Record<string, string> = { rise: `translateY(${k * 70}px)`, slide: `translateX(${k * (i % 2 ? 130 : -130)}px)`, zoom: `scale(${0.55 + 0.45 * pop(t)})`, flip: `perspective(900px) rotateX(${k * 75}deg)`, drop: `translateY(${(pop(t) - 1) * 120}px)`, blur: `scale(${1 + k * 0.1})` };
    return { opacity: interpolate(now - t, [0, 0.16], [0, 1], c), transform: m[p.move] ?? m.rise, filter: p.move === "blur" && k > 0.02 ? `blur(${k * 16}px)` : undefined };
  };
  const count = (s: string, t: number) => { // the first figure counts up, everything else stays as written; years do not count
    const m = s.match(/^(\D*)([\d,]+(?:\.\d+)?)(.*)$/);
    if (!m || /^(19|20)\d\d$/.test(m[2]) || m[2].replace(/\D/g, "").length > 7) return s;
    const v = parseFloat(m[2].replace(/,/g, "")), dec = (m[2].split(".")[1] ?? "").length, u = interpolate(now - t, [0.05, 0.9], [0, 1], { ...c, easing: Easing.out(Easing.cubic) });
    const x = (v * u).toFixed(dec);
    return u >= 1 ? s : `${m[1]}${m[2].includes(",") ? Number(x).toLocaleString("en-IN") : x}${m[3]}`;
  };
  // ---- surfaces: how the card and its boxes are made
  const back: Record<string, React.CSSProperties> = {
    flat: { background: bg }, glow: { background: `radial-gradient(75% 95% at 88% 0%, ${mix(p.accent2, 62)}, transparent 72%), radial-gradient(60% 80% at 0% 100%, ${mix(hot, 26)}, transparent 70%), ${bg}` },
    grid: { background: `linear-gradient(${mix(ink, 9)} 2px, transparent 2px) 0 0/54px 54px, linear-gradient(90deg, ${mix(ink, 9)} 2px, transparent 2px) 0 0/54px 54px, ${bg}` },
    dots: { background: `radial-gradient(${mix(ink, 17)} 3.4px, transparent 4px) 0 0/34px 34px, ${bg}` },
    paper: { background: `repeating-linear-gradient(transparent 0 58px, ${mix(ink, 13)} 58px 60px), ${bg}` },
    chalk: { background: `radial-gradient(80% 90% at 40% 30%, rgba(255,255,255,.07), transparent 70%), ${bg}` },
    glass: { background: `linear-gradient(135deg, ${mix(p.accent2, 78)}, ${bg} 55%, ${mix(hot, 40)}), ${bg}` },
    bold: { background: bg }, stripe: { background: `repeating-linear-gradient(-45deg, ${mix(hot, 9)} 0 26px, transparent 26px 60px), ${bg}` },
  };
  const box = (on = false): React.CSSProperties => {
    const r = { boxSizing: "border-box" as const };
    if (hand) return { ...r, border: `4px ${on ? "solid" : "dashed"} ${on ? hot : "rgba(244,246,239,.6)"}`, borderRadius: "34px 22px 38px 18px/22px 36px 20px 34px" };
    if (paper) return { ...r, border: `4px solid ${on ? hot : mix(ink, 75)}`, background: on ? mix(hot, 16) : "rgba(255,255,255,.55)", borderRadius: "14px 26px 12px 30px/26px 12px 30px 14px" };
    if (bold) return { ...r, background: on ? hot : mix(ink, 11), borderRadius: 10 };
    if (p.skin === "glass") return { ...r, background: mix(bg, on ? 78 : 58), border: `2px solid ${on ? hot : mix(ink, 34)}`, borderRadius: 38 };
    if (p.skin === "grid") return { ...r, background: bg, border: `3px solid ${on ? hot : mix(ink, 42)}`, borderRadius: 8 };
    if (p.skin === "dots") return { ...r, background: bg, border: `4px solid ${ink}`, boxShadow: `9px 9px 0 ${on ? hot : mix(ink, 45)}`, borderRadius: 20 };
    return { ...r, background: `color-mix(in srgb, ${ink} ${on ? 13 : 8}%, ${bg})`, border: `2px solid ${on ? hot : mix(ink, 15)}`, borderRadius: 30 };
  };
  const inkOn = (on: boolean) => (bold && on ? bg : ink); // letters inside a filled accent box
  const hotOn = (on: boolean) => (bold && on ? bg : hot);
  const soft = mix(ink, 78);
  const Pic: React.FC<{ x: { icon?: string; obj?: string }; s: number; col?: string; plain?: boolean; t?: number }> = ({ x, s, col, plain, t = 0 }) => {
    const wob = Math.sin((now + t) * 2.4) * 3;
    if (x.obj && !hand) return <Img src={staticFile(x.obj)} style={{ width: s, height: s, objectFit: "contain", flexShrink: 0, transform: `translateY(${wob}px) rotate(${wob * 0.7}deg)`, filter: "drop-shadow(0 12px 16px rgba(0,0,0,.35))" }} />;
    const I = icons[(x.icon ?? "Sparkles") as keyof typeof icons] ?? icons.Sparkles;
    if (plain || hand || paper) return <I size={s * 0.86} strokeWidth={hand ? 1.7 : 2.2} color={col ?? hot} style={{ flexShrink: 0 }} />;
    return <div style={{ width: s, height: s, borderRadius: s * 0.28, flexShrink: 0, background: hot, display: "flex", alignItems: "center", justifyContent: "center" }}><I size={s * 0.58} strokeWidth={2.3} color={bg} /></div>;
  };
  // ---- titles
  const TH = p.title && !["hero", "wall", "map", "date", "bignum"].includes(p.layout) ? 118 : 0, BH = H - p.top - TH - 50;
  const words = p.title.split(" "), key = words.reduce((a, x, i) => (x.length > words[a].length ? i : a), 0);
  const Title: React.FC<{ max?: number; room?: number; mid?: boolean }> = ({ max = 78, room = IW, mid }) => {
    const extra = p.head === "object" && p.obj ? 124 : p.head === "ticker" ? 84 : p.head === "marker" ? 44 : 0;
    const size = fit(p.title, max, room - extra), u = at(0.08), T: React.CSSProperties = { ...F, fontSize: size, lineHeight: 1.12, color: ink, whiteSpace: "nowrap" };
    const line = (children: React.ReactNode, st: React.CSSProperties = {}) => <div style={{ display: "flex", alignItems: "center", justifyContent: mid ? "center" : "flex-start", height: max * 1.22, ...enter(0.05), ...st }}>{children}</div>;
    if (p.head === "marker") return line(<div style={{ position: "relative", ...T, padding: "0 20px" }}><div style={{ position: "absolute", left: 0, top: "14%", height: "76%", width: `${at(0.25, 0.45) * 100}%`, background: bold ? mix(ink, 16) : mix(hot, 46), borderRadius: "10px 26px 8px 22px", transform: "rotate(-1deg)" }} /><span style={{ position: "relative" }}>{p.title}</span></div>);
    if (p.head === "underline") return line(<div style={{ position: "relative", ...T }}>{p.title}<svg viewBox="0 0 400 24" preserveAspectRatio="none" style={{ position: "absolute", left: 0, bottom: -14, width: "100%", height: 22, overflow: "visible", clipPath: `inset(-20px ${(1 - at(0.3, 0.5)) * 100}% -20px 0)` }}><path d="M4 14 C 90 2, 180 22, 396 8" fill="none" stroke={hot} strokeWidth={7} strokeLinecap="round" vectorEffect="non-scaling-stroke" /></svg></div>);
    if (p.head === "ticker") return line(<div style={{ display: "flex", alignItems: "center", background: hot, height: max * 1.12, paddingRight: 34, clipPath: `inset(0 ${(1 - u) * 100}% 0 0)`, borderRadius: 6 }}><div style={{ width: 16, height: "100%", background: ink, marginRight: 30 }} /><span style={{ ...T, fontSize: Math.min(size, max * 0.86), color: bg }}>{p.title}</span></div>);
    if (p.head === "neon") return line(<span style={{ ...T, color: ink, textShadow: `0 0 ${10 + 3 * Math.sin(now * 9)}px ${hot}, 0 0 34px ${hot}, 0 0 70px ${hot}` }}>{p.title}</span>);
    if (p.head === "glitch") { const g = now < 0.55 || (now * 2) % 3 < 0.12 ? Math.round(Math.sin(now * 90) * 9) : 0; return line(<span style={{ ...T, textShadow: `${3 + g}px 0 ${hot}, ${-3 - g}px 0 ${p.accent2}` }}>{p.title}</span>); }
    if (p.head === "object" && p.obj) return line(<><Pic x={{ obj: p.obj }} s={104} /><span style={{ ...T, marginLeft: 20 }}>{p.title}</span></>);
    return line(<span style={T}>{words.map((x, i) => <span key={i} style={{ color: words.length > 1 && i === key ? hot : ink }}>{x}{i < words.length - 1 ? " " : ""}</span>)}</span>); // big: the strong word coloured
  };
  const Label: React.FC<{ s: string; max: number; room: number; col?: string; big?: boolean }> = ({ s, max, room, col, big }) => { // one line, or two where it is long
    const ws = s.split(" "), fam = big ? font : body, st = big ? F : B;
    let two = "";
    if (ws.length > 1 && fit(s, max, room, fam) < max * 0.72) { let best = 1; for (let i = 1; i < ws.length; i++) if (Math.max(ws.slice(0, i).join(" ").length, ws.slice(i).join(" ").length) < Math.max(ws.slice(0, best).join(" ").length, ws.slice(best).join(" ").length)) best = i; two = ws.slice(best).join(" "); s = ws.slice(0, best).join(" "); }
    const size = Math.min(fit(s, max, room, fam), two ? fit(two, max, room, fam) : 999);
    return <div style={{ ...st, fontSize: size, lineHeight: 1.14, color: col ?? ink, whiteSpace: "nowrap" }}>{s}{two && <><br />{two}</>}</div>;
  };
  const Value: React.FC<{ x: KitItem; max: number; room: number; col?: string }> = ({ x, max, room, col }) => <div style={{ ...F, fontSize: fit(x.value ?? "", max, room), lineHeight: 1.06, color: col ?? hot, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>{count(x.value ?? "", x.t)}</div>;
  const row: React.CSSProperties = { display: "flex", alignItems: "center" }, col: React.CSSProperties = { display: "flex", flexDirection: "column" };
  const gap = 24, cw = (IW - gap * (n - 1)) / Math.max(1, n), rh = Math.min(150, (BH - 18 * (n - 1)) / Math.max(1, n));
  const last = p.items[n - 1], one = p.items[0];
  const top = Math.max(...p.items.map((x) => x.share ?? 0), 0.001);
  // ---- layouts
  const L: Record<string, () => React.ReactNode> = {
    versus: () => <div style={{ ...row, height: BH, gap: 34, position: "relative" }}>{p.items.map((x, i) => { const s = (IW - 34) / 2, pic = Math.min(190, BH * (x.value ? 0.38 : 0.46)); return (
      <div key={i} style={{ ...box(!x.low && p.items.some((y) => y.low)), ...col, alignItems: "center", justifyContent: "center", gap: 12, width: s, height: BH, padding: 20, ...enter(x.t, i) }}>
        <Pic x={x} s={pic} t={i} />{x.value && <Value x={x} max={84} room={s - 60} col={hotOn(!x.low)} />}<div style={{ textAlign: "center" }}><Label s={x.label} max={58} room={s - 50} big col={inkOn(!x.low && p.items.some((y) => y.low))} /></div>
      </div>); })}<div style={{ position: "absolute", left: IW / 2 - 56, top: BH / 2 - 56, width: 112, height: 112, borderRadius: 60, background: hot, border: `8px solid ${bg}`, boxSizing: "border-box", ...row, justifyContent: "center", ...F, fontSize: 46, color: bg, transform: `scale(${pop(last.t)}) rotate(-6deg)` }}>VS</div></div>,
    ranking: () => <div style={{ ...col, gap: 18, height: BH, justifyContent: "center" }}>{p.items.map((x, i) => (
      <div key={i} style={{ ...box(i === 0), ...row, height: rh, gap: 28, padding: "0 32px", ...enter(x.t, i) }}>
        <div style={{ ...F, fontSize: rh * 0.72, width: 90, textAlign: "center", color: i ? "transparent" : hotOn(true), WebkitTextStroke: i ? `3px ${soft}` : undefined }}>{i + 1}</div>
        {(x.obj || x.icon) && <Pic x={x} s={rh * 0.66} t={i} />}<div style={{ flex: 1 }}><Label s={x.label} max={58} room={IW - 200 - rh * 0.66 - (x.value ? 260 : 0)} big col={inkOn(i === 0)} /></div>{x.value && <Value x={x} max={60} room={230} col={hotOn(i === 0)} />}
      </div>))}</div>,
    stats: () => { const two = n === 4, w = two ? (IW - gap) / 2 : cw, h = two ? (BH - gap) / 2 : BH; return <div style={{ display: "flex", flexWrap: "wrap", gap }}>{p.items.map((x, i) => (
      <div key={i} style={{ ...box(i === 0), width: w, height: h, ...(two ? { ...row, gap: 22, padding: "0 26px" } : { ...col, justifyContent: "center", gap: 10, padding: "0 28px" }), ...enter(x.t, i) }}>
        <Pic x={x} s={two ? 92 : Math.min(120, h * 0.3)} t={i} /><div><Value x={x} max={two ? 74 : 104} room={w - (two ? 170 : 60)} col={hotOn(i === 0)} /><Label s={x.label} max={40} room={w - (two ? 170 : 60)} col={bold && i === 0 ? bg : soft} /></div>
      </div>))}</div>; },
    checklist: () => <div style={{ ...col, justifyContent: "space-evenly", height: BH }}>{p.items.map((x, i) => { const s = Math.min(96, rh * 0.8); return (
      <div key={i} style={{ ...row, gap: 30, ...enter(x.t, i) }}>
        <div style={{ width: s, height: s, flexShrink: 0, ...box(true), borderRadius: hand || paper ? undefined : 24, background: hand || paper ? undefined : bold ? hot : mix(hot, 20) }}><svg viewBox="0 0 24 24" style={{ width: "100%", height: "100%", overflow: "visible" }}><path d={x.low ? "M6 6 L18 18 M18 6 L6 18" : "M5 13 L10 18 L21 4"} fill="none" stroke={hotOn(true)} strokeWidth={3.2} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - at(x.t + 0.2, 0.4)} /></svg></div>
        <div style={{ flex: 1 }}><Label s={x.label} max={66} room={IW - s - 40 - (x.value ? 260 : 130)} big /></div>{x.value ? <Value x={x} max={60} room={230} /> : (x.obj || x.icon) && <Pic x={x} s={s} plain t={i} />}
      </div>); })}</div>,
    hero: () => { const s = Math.min(330, BH * 0.9); return <div style={{ ...row, height: BH, gap: 44, flexDirection: p.flip ? "row-reverse" : "row" }}>
      <div style={{ position: "relative", width: s, height: s, flexShrink: 0, ...row, justifyContent: "center", transform: `scale(${0.4 + 0.6 * pop(0.1)}) rotate(${(1 - pop(0.1)) * -25}deg)` }}><div style={{ position: "absolute", inset: 0, borderRadius: "50%", background: mix(hot, 26), border: `5px dashed ${mix(hot, 80)}`, transform: `rotate(${now * 14}deg)`, boxSizing: "border-box" }} /><Pic x={{ obj: p.obj ?? one?.obj, icon: one?.icon }} s={s * 0.68} /></div>
      <div style={{ ...col, gap: 16, flex: 1, ...enter(0.22) }}><Label s={p.title} max={118} room={IW - s - 50} big />{one?.label && <div style={{ ...enter(one.t + 0.2) }}><Label s={one.label} max={48} room={IW - s - 60} col={hot} /></div>}</div></div>; },
    wall: () => { const ls = words.length <= 1 ? [p.title] : words.length === 2 ? words : [words.slice(0, Math.ceil(words.length / 2)).join(" "), words.slice(Math.ceil(words.length / 2)).join(" ")]; const lh = (BH - (one?.label ? 80 : 0)) / ls.length; return <div style={{ ...col, height: BH, justifyContent: "center", alignItems: p.flip ? "flex-start" : "center" }}>
      {ls.map((x, i) => <div key={i} style={{ ...F, fontSize: Math.min(fit(x, 230, IW), lh * 0.92), lineHeight: 1.03, color: i === ls.length - 1 ? hot : ink, whiteSpace: "nowrap", ...enter(0.05 + i * 0.16, i) }}>{x}</div>)}{one?.label && <div style={{ marginTop: 14, ...enter(one.t + 0.3) }}><Label s={one.label} max={50} room={IW} col={soft} /></div>}</div>; },
    specs: () => { const s = Math.min(380, BH); const img = p.items.find((x) => x.img)?.img; return <div style={{ ...row, gap: 40, height: BH, flexDirection: p.flip ? "row-reverse" : "row" }}>
      <div style={{ width: s, height: BH, flexShrink: 0, ...box(true), overflow: "hidden", ...row, justifyContent: "center", ...enter(0.1) }}>{img ? <Img src={staticFile(img)} style={{ width: "100%", height: "100%", objectFit: "cover", transform: `scale(${1.03 + 0.06 * now / p.d})` }} /> : <Pic x={{ obj: p.obj, icon: one.icon }} s={s * 0.64} plain col={hotOn(true)} />}</div>
      <div style={{ ...col, flex: 1, height: BH, justifyContent: "space-evenly" }}>{p.items.map((x, i) => <div key={i} style={{ borderBottom: i < n - 1 ? `3px ${hand ? "dashed" : "solid"} ${mix(ink, 24)}` : undefined, paddingBottom: 10, ...enter(x.t, i) }}><Value x={x} max={Math.min(78, BH / n * 0.5)} room={IW - s - 50} /><Label s={x.label} max={Math.min(40, BH / n * 0.27)} room={IW - s - 50} col={soft} /></div>)}</div></div>; },
    timeline: () => <div style={{ position: "relative", height: BH, ...row, gap }}><div style={{ position: "absolute", left: 0, top: BH * 0.44, height: 9, borderRadius: 5, width: IW * interpolate(now, [0.1, Math.max(0.8, last.t + 0.4)], [0, 1], c), background: hot }} />{p.items.map((x, i) => (
      <div key={i} style={{ width: cw, height: BH, position: "relative" }}>
        <div style={{ position: "absolute", bottom: BH * 0.56 + 34, left: 0, width: cw, ...col, alignItems: "center", ...enter(x.t, i) }}>{x.value ? <Value x={x} max={72} room={cw - 8} /> : <Pic x={x} s={Math.min(120, BH * 0.3)} t={i} />}</div>
        <div style={{ position: "absolute", left: cw / 2 - 23, top: BH * 0.44 - 18, width: 46, height: 46, borderRadius: 30, background: bg, border: `10px solid ${hot}`, boxSizing: "border-box", transform: `scale(${pop(x.t)})` }} />
        <div style={{ position: "absolute", top: BH * 0.44 + 50, left: 0, width: cw, textAlign: "center", ...enter(x.t + 0.1, i) }}><Label s={x.label} max={48} room={cw - 8} /></div>
      </div>))}</div>,
    steps: () => <div style={{ ...row, height: BH, gap: 52 }}>{p.items.map((x, i) => { const w = (IW - 52 * (n - 1)) / n; return (
      <div key={i} style={{ position: "relative", width: w, height: BH * 0.94, ...box(false), ...col, alignItems: "center", justifyContent: "center", gap: 18, ...enter(x.t, i) }}>
        <div style={{ position: "absolute", left: 18, top: 14, width: 62, height: 62, borderRadius: 40, background: hot, color: bg, ...F, fontSize: 38, ...row, justifyContent: "center" }}>{i + 1}</div>
        <Pic x={x} s={Math.min(150, BH * 0.36)} plain t={i} /><div style={{ textAlign: "center" }}><Label s={x.label} max={46} room={w - 34} big /></div>
        {i < n - 1 && <icons.ChevronRight size={56} strokeWidth={4} color={hot} style={{ position: "absolute", right: -54, top: BH * 0.47 - 28 }} />}
      </div>); })}</div>,
    map: () => { const ty = BH * 0.32; return <div style={{ position: "relative", height: BH }}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 0, ...row, justifyContent: "center", ...enter(0.05) }}><div style={{ ...box(true), padding: "8px 40px" }}><div style={{ ...F, fontSize: fit(p.title, 70, 760), color: inkOn(true), whiteSpace: "nowrap", lineHeight: 1.25 }}>{p.title}</div></div></div>
      <svg width={IW} height={BH} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>{p.items.map((x, i) => { const cx = i * (cw + gap) + cw / 2; return <path key={i} d={`M${IW / 2} ${ty * 0.94} C ${IW / 2} ${ty * 1.35}, ${cx} ${ty * 1.05}, ${cx} ${ty * 1.6}`} fill="none" stroke={hot} strokeWidth={6} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - at(Math.max(0, x.t - 0.12), 0.4)} opacity={now > x.t - 0.12 ? 1 : 0} />; })}</svg>
      {p.items.map((x, i) => <div key={i} style={{ position: "absolute", left: i * (cw + gap), top: ty * 1.62, width: cw, height: BH - ty * 1.62, ...box(false), ...col, alignItems: "center", justifyContent: "center", gap: 10, ...enter(x.t + 0.1, i) }}><Pic x={x} s={Math.min(120, BH * 0.24)} plain t={i} />{x.value && <Value x={x} max={52} room={cw - 30} />}<div style={{ textAlign: "center" }}><Label s={x.label} max={46} room={cw - 26} big /></div></div>)}</div>; },
    notification: () => <div style={{ ...col, gap: 18, height: BH, justifyContent: "center" }}>{p.items.map((x, i) => { const u = pop(x.t); return (
      <div key={i} style={{ ...box(false), ...row, gap: 28, height: rh, padding: "0 30px", opacity: Math.min(1, u * 2), transform: `translateY(${(1 - u) * -90}px) scale(${0.92 + 0.08 * u})`, boxShadow: "0 16px 34px rgba(0,0,0,.22)" }}><Pic x={x} s={rh * 0.64} t={i} /><div style={{ flex: 1 }}><Label s={x.label} max={56} room={IW - rh - (x.value ? 340 : 110)} big /></div>{x.value ? <Value x={x} max={62} room={230} /> : <div style={{ width: 18, height: 18, borderRadius: 10, background: hot, transform: `scale(${1 + 0.25 * Math.sin(now * 7)})` }} />}</div>); })}</div>,
    hud: () => <div style={{ position: "relative", height: BH, ...col, justifyContent: "space-evenly", padding: "10px 40px", boxSizing: "border-box" }}>{[0, 1, 2, 3].map((k) => <div key={k} style={{ position: "absolute", [k % 2 ? "right" : "left"]: 0, [k > 1 ? "bottom" : "top"]: 0, width: 58, height: 58, [`border${k > 1 ? "Bottom" : "Top"}`]: `7px solid ${hot}`, [`border${k % 2 ? "Right" : "Left"}`]: `7px solid ${hot}`, opacity: at(0.1) }} />)}{p.items.map((x, i) => { const seg = 22, share = x.share === undefined ? (x.low === undefined ? 0 : x.low ? 0.23 : 0.91) : x.share / top; return (
      <div key={i} style={{ ...row, gap: 26, ...enter(x.t, i) }}><Pic x={x} s={Math.min(96, rh * 0.8)} t={i} /><div style={{ flex: 1 }}><div style={{ ...row, justifyContent: "space-between" }}><Label s={x.label} max={52} room={x.value ? 440 : 680} big />{x.value && <Value x={x} max={54} room={240} />}</div>{share > 0 && <div style={{ display: "flex", gap: 7, marginTop: 10 }}>{Array.from({ length: seg }, (_, k) => <div key={k} style={{ flex: 1, height: 26, transform: "skewX(-16deg)", background: k < Math.max(1, Math.round(share * seg * at(x.t + 0.15, 0.8))) ? (x.low ? p.accent2 : hot) : mix(ink, 15) }} />)}</div>}</div></div>); })}</div>,
    chat: () => <div style={{ ...col, gap: 20, height: BH, justifyContent: "center" }}>{(n ? p.items : [{ label: p.title, t: 0.1 } as KitItem]).map((x, i) => { const me = i % 2 === 1, u = pop(x.t); return <div key={i} style={{ alignSelf: me ? "flex-end" : "flex-start", ...row, gap: 18, flexDirection: me ? "row-reverse" : "row", opacity: Math.min(1, u * 2), transform: `scale(${0.6 + 0.4 * u})`, transformOrigin: me ? "100% 100%" : "0 100%" }}><Pic x={x} s={Math.min(92, rh * 0.8)} t={i} /><div style={{ background: me ? hot : mix(ink, 14), borderRadius: me ? "36px 36px 8px 36px" : "36px 36px 36px 8px", padding: "20px 36px" }}><Label s={x.value ? `${x.value} ${x.label}` : x.label} max={58} room={680} big col={me ? bg : ink} /></div></div>; })}</div>,
    // ---- figures
    bignum: () => <div style={{ ...row, height: BH, gap: 30, flexDirection: p.flip ? "row-reverse" : "row" }}><div style={{ flex: 1, ...col, justifyContent: "center" }}>{p.title && <div style={enter(0.05)}><Label s={p.title} max={54} room={650} /></div>}<div style={{ transform: `scale(${0.8 + 0.2 * pop(one.t)})`, transformOrigin: "0 60%" }}><Value x={one} max={Math.min(300, BH * 0.56)} room={(p.obj || one.obj || one.icon) ? 660 : IW} /></div>{one.label !== p.title && <div style={enter(one.t + 0.25)}><Label s={one.label} max={56} room={650} col={soft} /></div>}</div><Pic x={{ obj: p.obj ?? one.obj, icon: one.icon }} s={Math.min(280, BH * 0.72)} /></div>,
    bars: () => { const bh = BH - 150; return <div style={{ ...row, alignItems: "flex-end", gap: 36, height: BH }}>{p.items.map((x, i) => { const w = (IW - 36 * (n - 1)) / n, best = (x.share ?? 0) >= top; return <div key={i} style={{ width: w, ...col, alignItems: "center" }}><div style={{ opacity: at(x.t + 0.2) }}><Value x={x} max={68} room={w - 6} col={best ? hot : ink} /></div><div style={{ width: Math.min(w, 230), height: Math.max(10, bh * ((x.share ?? 0) / top) * at(x.t, 0.9)), margin: "6px 0 10px", borderRadius: hand ? 4 : "20px 20px 4px 4px", background: hand ? `repeating-linear-gradient(-45deg, ${best ? hot : soft} 0 7px, transparent 7px 15px)` : best ? hot : mix(ink, 36), border: hand ? `4px solid ${best ? hot : soft}` : undefined, boxSizing: "border-box" }} /><div style={{ height: 62, ...row, textAlign: "center", opacity: at(x.t) }}><Label s={x.label} max={42} room={w - 6} /></div></div>; })}</div>; },
    hbars: () => <div style={{ ...col, justifyContent: "space-evenly", height: BH }}>{p.items.map((x, i) => { const best = (x.share ?? 0) >= top; return <div key={i} style={enter(x.t, i)}><div style={{ ...row, justifyContent: "space-between", marginBottom: 8 }}><Label s={x.label} max={50} room={620} big /><Value x={x} max={56} room={300} col={best ? hot : ink} /></div><div style={{ height: Math.min(46, rh * 0.3), borderRadius: 30, background: mix(ink, 13), overflow: "hidden" }}><div style={{ height: "100%", borderRadius: 30, width: `${100 * ((x.share ?? 0) / top) * at(x.t + 0.1, 0.9)}%`, background: best ? hot : mix(ink, 46) }} /></div></div>; })}</div>,
    beforeafter: () => <div style={{ ...row, height: BH, gap: 0 }}>{p.items.slice(0, 2).map((x, i) => { const w = (IW - 130) / 2; return <React.Fragment key={i}>{i === 1 && <div style={{ width: 130, ...row, justifyContent: "center" }}><icons.ArrowRight size={96 * pop(x.t)} strokeWidth={3.4} color={hot} /></div>}<div style={{ ...box(i === 1), width: w, height: BH * 0.94, ...col, alignItems: "center", justifyContent: "center", gap: 12, ...enter(x.t, i) }}>{!x.value && <Pic x={x} s={Math.min(150, BH * 0.4)} />}{x.value && <div style={{ position: "relative" }}><Value x={x} max={118} room={w - 50} col={i ? hotOn(true) : soft} />{i === 0 && <div style={{ position: "absolute", left: "-4%", top: "50%", height: 9, borderRadius: 5, background: p.accent2, width: `${108 * at(last.t + 0.1, 0.35)}%`, transform: "rotate(-5deg)" }} />}</div>}<div style={{ textAlign: "center" }}><Label s={x.label} max={50} room={w - 40} col={i ? inkOn(true) : soft} /></div></div></React.Fragment>; })}</div>,
    line: () => { const gh = BH - 130, X = (i: number) => (n === 1 ? IW / 2 : 80 + (i * (IW - 160)) / (n - 1)), Y = (x: KitItem) => 84 + (gh - 84) * (1 - (x.share ?? 0) / top); const d = p.items.map((x, i) => `${i ? "L" : "M"}${X(i)} ${Y(x)}`).join(" "), u = interpolate(now, [one.t, Math.max(one.t + 0.7, last.t + 0.35)], [0, 1], c); return <div style={{ position: "relative", height: BH }}><svg width={IW} height={BH} style={{ position: "absolute", overflow: "visible" }}><path d={`${d} L${X(n - 1)} ${gh + 24} L${X(0)} ${gh + 24} Z`} fill={mix(hot, 20)} opacity={at(last.t + 0.3)} /><path d={`M20 ${gh + 24} H${IW - 20}`} stroke={mix(ink, 35)} strokeWidth={4} /><path d={d} fill="none" stroke={hot} strokeWidth={11} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - u} />{p.items.map((x, i) => <circle key={i} cx={X(i)} cy={Y(x)} r={17 * pop(x.t + 0.1)} fill={bg} stroke={hot} strokeWidth={9} />)}</svg>{p.items.map((x, i) => <React.Fragment key={i}><div style={{ position: "absolute", left: X(i) - 130, width: 260, top: Y(x) - 88, ...row, justifyContent: "center", opacity: at(x.t + 0.15) }}><Value x={x} max={54} room={240} col={ink} /></div><div style={{ position: "absolute", left: X(i) - 130, width: 260, top: gh + 38, textAlign: "center", opacity: at(x.t) }}><Label s={x.label} max={42} room={Math.min(250, IW / n - 10)} col={soft} /></div></React.Fragment>)}</div>; },
    ring: () => { const s = Math.min(BH, 420), r = 42, q = Math.min(1, (parseFloat((one.value ?? "0").replace(/[^\d.]/g, "")) || 0) / 100); return <div style={{ ...row, height: BH, gap: 56, flexDirection: p.flip ? "row-reverse" : "row" }}><div style={{ position: "relative", width: s, height: s, flexShrink: 0 }}><svg viewBox="0 0 100 100" style={{ width: s, height: s, transform: "rotate(-90deg)" }}><circle cx={50} cy={50} r={r} fill="none" stroke={mix(ink, 15)} strokeWidth={11} /><circle cx={50} cy={50} r={r} fill="none" stroke={hot} strokeWidth={11} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - q * at(one.t, 1.0)} /></svg><div style={{ position: "absolute", inset: 0, ...row, justifyContent: "center" }}><Value x={one} max={s * 0.27} room={s * 0.62} col={ink} /></div></div><div style={{ flex: 1, ...enter(one.t + 0.15) }}><Label s={one.label} max={76} room={IW - s - 60} big /></div></div>; },
    pictogram: () => { const m = (one.value ?? "").match(/(\d+)\D+(\d+)/), all = m && +m[2] <= 10 && one.value!.includes("%") === false ? +m[2] : 10, on = m && all === +m[2] ? +m[1] : Math.round((parseFloat((one.value ?? "0").replace(/[^\d.]/g, "")) || 0) / 10); const s = Math.min(150, IW / Math.min(all, 5) - 26, (BH - 110) / (all > 5 ? 2 : 1) - 10); return <div style={{ ...col, height: BH, justifyContent: "center", alignItems: "center", gap: 18 }}><div style={{ display: "flex", flexWrap: "wrap", justifyContent: "center", gap: 10, width: (s + 26) * Math.min(all, 5) }}>{Array.from({ length: all }, (_, i) => <icons.UserRound key={i} size={s} strokeWidth={2} color={i < on && now > one.t + 0.2 + i * 0.07 ? hot : mix(ink, 32)} fill={i < on && now > one.t + 0.2 + i * 0.07 ? hot : "none"} style={{ opacity: at(i * 0.03) }} />)}</div><div style={{ ...row, gap: 24 }}><Value x={one} max={84} room={330} /><Label s={one.label} max={50} room={560} /></div></div>; },
    date: () => { const m = (one.value ?? "").match(/(\d{1,2})\s+([A-Za-z]+)|([A-Za-z]+)\s+(\d{1,2})/), day = m ? m[1] ?? m[4] : one.value ?? "", month = m ? (m[2] ?? m[3]).slice(0, 9) : ""; const s = Math.min(BH, 400); return <div style={{ ...row, height: BH, gap: 54, flexDirection: p.flip ? "row-reverse" : "row" }}><div style={{ width: s, height: s, flexShrink: 0, borderRadius: 40, overflow: "hidden", background: "#fff", boxShadow: "0 24px 50px rgba(0,0,0,.4)", transform: `perspective(900px) rotateX(${(1 - at(0.05, 0.6)) * -80}deg) rotate(-3deg)`, transformOrigin: "50% 0" }}><div style={{ height: "30%", background: hot, ...row, justifyContent: "center", ...F, fontSize: fit(month.toUpperCase() || " ", 66, s - 40), color: bg }}>{month.toUpperCase()}</div><div style={{ height: "70%", ...row, justifyContent: "center", ...F, fontSize: fit(day, 230, s - 50), color: "#15161c" }}>{day}</div></div><div style={{ flex: 1, ...col, gap: 14, ...enter(0.25) }}><Label s={p.title || one.label} max={98} room={IW - s - 60} big />{p.title && one.label !== p.title && <Label s={one.label} max={50} room={IW - s - 60} col={hot} />}</div></div>; },
    score: () => { const m = (one.value ?? "").match(/([\d.]+)\D+(\d+)/), all = m ? Math.min(10, +m[2]) : 5, v = m ? +m[1] : 0, s = Math.min(130, IW / all - 14); return <div style={{ ...col, height: BH, justifyContent: "center", alignItems: "center", gap: 22 }}><div style={{ display: "flex", gap: 14 }}>{Array.from({ length: all }, (_, i) => { const on = Math.max(0, Math.min(1, v - i)); return <div key={i} style={{ position: "relative", width: s, height: s, transform: `scale(${pop(one.t + i * 0.08)})` }}><icons.Star size={s} strokeWidth={1.8} color={mix(ink, 45)} /><div style={{ position: "absolute", left: 0, top: 0, width: s * on, overflow: "hidden" }}><icons.Star size={s} strokeWidth={1.8} color={hot} fill={hot} /></div></div>; })}</div><div style={{ ...row, gap: 26 }}><Value x={one} max={110} room={330} /><Label s={one.label} max={54} room={540} /></div></div>; },
  };
  const ease = (x: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3), e = Math.min(ease(now / 0.35), ease((p.d - now) / 0.35));
  const card = (
    <div style={{ position: "absolute", left: 0, top: 0, width: W, height: H, overflow: "hidden", ...(back[p.skin] ?? back.flat), ...(p.place === "top" ? { transform: `translateY(${(e - 1) * 108}%)`, boxShadow: "0 10px 40px rgba(0,0,0,.55)" } : { borderRadius: bold || p.skin === "grid" ? 22 : 54, border: `3px solid ${mix(ink, 20)}`, boxSizing: "border-box" }) }}>
      <div style={{ position: "absolute", left: PAD, width: IW, top: p.top }}>{TH > 0 && <div style={{ height: TH }}><Title /></div>}{(L[p.layout] ?? L.stats)()}</div>
      {p.note && <div style={{ position: "absolute", right: PAD, bottom: 10, ...B, fontSize: 24, color: soft }}>{p.note}</div>}
    </div>);
  if (p.spot) {
    const q = p.spot, far = 1 - e, w = W * q.s, h = H * q.s;
    const come = { left: `translateX(${-far * (q.x + w + 80)}px)`, right: `translateX(${far * (q.cw - q.x + 80)}px)`, up: `translateY(${-far * (q.y + h + 80)}px)`, down: `translateY(${far * (q.ch - q.y + 80)}px)` }[q.from ?? "up"];
    if (q.boxes) { // loose cards around the speaker, each comes when it is said
      const leave = interpolate(p.d - now, [0, 0.3], [0, 1], c);
      return (
        <AbsoluteFill style={{ opacity: leave }}>
          {p.title && <div style={{ position: "absolute", left: q.x, top: q.y, background: hot, borderRadius: bold || p.skin === "grid" ? 8 : 40, padding: "10px 30px", ...F, fontSize: fit(p.title, 50, 620), color: design(hot), whiteSpace: "nowrap", boxShadow: "0 14px 30px rgba(0,0,0,.35)", ...enter(0.02) }}>{p.title}</div>}
          {p.items.map((x, i) => { const [bx, by, bw, bh] = q.boxes![i], u = pop(x.t), pic = Math.min(bh * 0.6, 120), sway = Math.sin(now * 1.5 + i * 1.9); return (
            <div key={i} style={{ position: "absolute", left: bx, top: by, width: bw, height: bh, perspective: 1100, opacity: Math.min(1, u * 1.8) }}>
              <div style={{ ...box(i === 0), ...row, width: bw, height: bh, gap: 20, padding: "0 24px", background: bold && i === 0 ? hot : bg, boxShadow: p.skin === "dots" ? `9px 9px 0 ${hot}` : "0 22px 44px rgba(0,0,0,.42)", transform: `scale(${0.6 + 0.4 * u}) rotateY(${(bx < q.cw / 2 - bw / 2 ? 1 : -1) * (7 + sway * 2)}deg) translateY(${sway * 5}px)` }}>
                <Pic x={x} s={pic} plain={!!x.obj} t={i} /><div style={{ ...col, flex: 1, gap: 2 }}>{x.value && <Value x={x} max={68} room={bw - pic - 76} col={hotOn(i === 0)} />}<Label s={x.label} max={x.value ? 38 : 50} room={bw - pic - 76} col={inkOn(i === 0)} big={!x.value} /></div>
              </div>
            </div>); })}
        </AbsoluteFill>);
    }
    const inner = <div style={{ position: "absolute", left: PAD, width: IW, top: p.top }}>{TH > 0 && <div style={{ height: TH }}><Title /></div>}{(L[p.layout] ?? L.stats)()}</div>;
    if (q.hole) { // a sheet over the whole picture, the speaker in a window of it
      const [a, b, hw, hh] = q.hole, r = 44;
      const shape = `M0 0H${q.cw}V${q.ch}H0Z M${a + r} ${b}H${a + hw - r}Q${a + hw} ${b} ${a + hw} ${b + r}V${b + hh - r}Q${a + hw} ${b + hh} ${a + hw - r} ${b + hh}H${a + r}Q${a} ${b + hh} ${a} ${b + hh - r}V${b + r}Q${a} ${b} ${a + r} ${b}Z`;
      return (
        <AbsoluteFill style={{ transform: q.cw > q.ch ? `translateX(${-far * 100}%)` : `translateY(${-far * 100}%)` }}>
          <div style={{ position: "absolute", inset: 0, ...(back[p.skin] ?? back.flat), clipPath: `path(evenodd, "${shape}")` }} />
          <div style={{ position: "absolute", left: a, top: b, width: hw, height: hh, boxSizing: "border-box", border: `7px solid ${hot}`, borderRadius: r }} />
          <div style={{ position: "absolute", left: q.x, top: q.y, width: W, height: H, transform: `scale(${q.s})`, transformOrigin: "0 0" }}>{inner}</div>
        </AbsoluteFill>);
    }
    const turn = (q.turn ?? 0) + Math.sin(now * 1.3) * (q.turn ? 2.2 : 0), sweep = interpolate(now, [0.55, 1.35], [-60, 160], c); // it keeps moving a little while it is read; one light runs over it
    return (
      <AbsoluteFill>
        <div style={{ position: "absolute", left: q.x, top: q.y, width: w, height: h, perspective: 1500, opacity: Math.min(1, e * 1.6), transform: come }}>
          <div style={{ width: w, height: h, transform: `rotateY(${turn + (q.turn ?? 0) * far * 2}deg) rotateZ(${q.lean ?? 0}deg)`, filter: "drop-shadow(0 26px 40px rgba(0,0,0,.45))" }}>
            <div style={{ position: "absolute", left: 0, top: 0, width: W, height: H, transform: `scale(${q.s})`, transformOrigin: "0 0" }}>{card}
              <div style={{ position: "absolute", inset: 0, borderRadius: bold || p.skin === "grid" ? 22 : 54, background: `linear-gradient(105deg, transparent ${sweep - 14}%, rgba(255,255,255,.16) ${sweep}%, transparent ${sweep + 14}%)` }} /></div>
          </div>
        </div>
      </AbsoluteFill>);
  }
  if (p.place === "top") return <AbsoluteFill>{card}</AbsoluteFill>;
  const w = W * p.scale, h = H * p.scale, go = 1 - e;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: p.place === "side" ? 72 : (1920 - w) / 2, top: p.place === "side" ? Math.max(40, (850 - h) / 2) : (1080 - h) / 2, width: w, height: h, opacity: Math.min(1, e * 1.5), transform: p.place === "side" ? `translateX(${-go * 160}px)` : `scale(${1 - go * 0.12})`, filter: "drop-shadow(0 34px 60px rgba(0,0,0,.5))" }}>
        <div style={{ position: "absolute", left: 0, top: 0, width: W, height: H, transform: `scale(${p.scale})`, transformOrigin: "0 0" }}>{card}</div>
      </div>
    </AbsoluteFill>);
};

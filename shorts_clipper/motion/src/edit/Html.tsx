import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { continueRender, delayRender } from "remotion";
import { icons } from "lucide-react";
import { SIX_FONTS } from "./Six";
import { AbsoluteFill, Easing, Img, interpolate, random, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

/** A design written by the model as HTML + Tailwind (checked and turned into a tree by design.py), set in motion here. */
export type Node = {
  tag: string; cls?: string; style?: Record<string, string>; attrs?: Record<string, string>; text?: string; kids?: Node[];
  t?: number; enter?: string; loop?: string; count?: [number, number, string, string]; type?: boolean; draw?: boolean; click?: number; grow?: boolean; from?: number;
};
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const out = Easing.bezier(0.16, 1, 0.3, 1);
const SVG = new Set(["svg", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "g"]);

const come = (kind: string, x: number): React.CSSProperties => {
  const q = interpolate(x, [0, kind === "slam" ? 0.2 : 0.5], [0, 1], { ...clamp, easing: kind === "slam" ? Easing.in(Easing.quad) : out });
  const k = 1 - q, b = x > 0 ? Math.exp(-7 * x) * Math.sin(16 * x) : 0;
  const m: Record<string, string> = {
    rise: `translateY(${90 * k}px)`, drop: `translateY(${-160 * k + b * 14}px)`, left: `translateX(${-260 * k}px)`, right: `translateX(${260 * k}px)`,
    zoom: `scale(${0.3 + 0.7 * q + b * 0.12})`, slam: `scale(${1 + 1.8 * k - b * 0.1})`, flip: `perspective(700px) rotateX(${80 * k}deg)`,
    turn: `perspective(700px) rotateY(${-100 * k}deg)`, blur: `scale(${1.12 - 0.12 * q})`,
  };
  return { transform: m[kind] ?? m.rise, opacity: interpolate(x, [0, 0.14], [0, 1], clamp), filter: k > 0.03 ? `blur(${k * (kind === "blur" ? 14 : 6)}px)` : undefined };
};
const live = (kind: string, x: number): string => {
  if (x <= 0) return "";
  const s = Math.min(1, x * 3);
  switch (kind) {
    case "float": return `translateY(${Math.sin(x * 2.2) * 5 * s}px) rotate(${Math.sin(x * 1.4) * 1.6}deg)`;
    case "shake": return `translate(${Math.sin(x * 46) * 3 * s}px, ${Math.cos(x * 53) * 2.4 * s}px) rotate(${Math.sin(x * 39) * 1.4}deg)`;
    case "pulse": return `scale(${1 + 0.06 * Math.max(0, Math.sin(x * 8)) * s})`;
    case "tilt": return `perspective(700px) rotateY(${Math.sin(x * 1.5) * 18 * s}deg) rotateX(${Math.cos(x * 1.1) * 6 * s}deg)`;
    case "spin": return `rotate(${x * 90}deg)`;
    case "glitch": return Math.floor(x * 14) % 4 === 0 ? `translateX(${(random(`g${Math.floor(x * 14)}`) - 0.5) * 22}px) skewX(${(random(`k${Math.floor(x * 14)}`) - 0.5) * 16}deg)` : "";
    default: return "";
  }
};

const El: React.FC<{ n: Node; now: number }> = ({ n, now }) => {
  const x = n.t === undefined ? 9 : now - n.t;
  const moving = n.t !== undefined || n.loop;
  let text = n.text;
  const y = n.from === undefined ? x : now - n.from; // counting, typing and drawing start when the box around it is there
  if (n.count) {
    const [a, b, pre, post] = n.count;
    const p = interpolate(y, [0.05, 1.1], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
    const v = a + (b - a) * p;
    text = pre + (Number.isInteger(b) ? Math.round(v) : v.toFixed(1)).toLocaleString("en-IN") + post;
  } else if (n.type && text) text = text.slice(0, Math.max(0, Math.floor((y - 0.1) * Math.max(30, text.length / 0.5))));
  const style: React.CSSProperties = { ...(n.style as React.CSSProperties) };
  if (moving) {
    const c = n.t === undefined ? {} : come(n.enter ?? "rise", x);
    const l = live(n.loop ?? "", x - 0.4);
    Object.assign(style, c, { transform: `${style.transform ?? ""} ${c.transform ?? ""} ${l}`.trim() });
    if (SVG.has(n.tag) && n.tag !== "svg") Object.assign(style, { transformBox: "fill-box", transformOrigin: "center" });
  }
  if (n.grow) Object.assign(style, { transform: `scaleY(${interpolate(y, [0, 0.7], [0, 1], { ...clamp, easing: out })})`, transformOrigin: "bottom", opacity: 1, filter: undefined });
  let press = 1;
  let cursor: React.ReactNode = null;
  if (n.click !== undefined) {
    const c = now - n.click;
    press = interpolate(c, [-0.05, 0.03, 0.2], [1, 0.9, 1], clamp);
    const p = interpolate(c, [-0.8, -0.05], [1, 0], { ...clamp, easing: Easing.bezier(0.3, 0, 0.1, 1) });
    style.transform = `${style.transform ?? ""} scale(${press})`;
    if (!n.cls?.match(/\b(absolute|fixed)\b/)) style.position = "relative";
    if (c > -0.8) cursor = (
      <>
        {c > 0 && c < 0.5 && <div style={{ position: "absolute", left: "50%", top: "50%", width: 20 + c * 160, height: 20 + c * 160, translate: "-50% -50%", borderRadius: 999, border: "2px solid currentColor", opacity: 1 - c * 2 }} />}
        <svg width={30} height={30} viewBox="0 0 24 24" style={{ position: "absolute", zIndex: 50, left: `calc(58% + ${p * 110}px)`, top: `calc(55% + ${p * 190}px)`, scale: `${press}`, filter: "drop-shadow(0 3px 4px rgba(0,0,0,.5))" }}>
          <path d="M5 2.5 L19.5 11.5 L12.7 13 L9.2 19.5 Z" fill="#fff" stroke="#111" strokeWidth={1.4} strokeLinejoin="round" />
        </svg>
      </>);
  }
  const attrs: Record<string, unknown> = { ...n.attrs };
  if (n.draw) Object.assign(attrs, { pathLength: 1, strokeDasharray: 1, strokeDashoffset: interpolate(y, [0, 1.2], [1, 0], { ...clamp, easing: Easing.inOut(Easing.quad) }) });
  if (n.draw) Object.assign(style, { transform: undefined, filter: undefined, opacity: y > 0 ? 1 : 0 });
  if (moving && !SVG.has(n.tag) && ["span", "b", "i", "strong", "em"].includes(n.tag) && !/\b(flex|block|grid|inline-block|inline-flex)\b/.test(n.cls ?? "")) style.display = "inline-block";
  if (n.tag === "br") return <br />;
  if (n.tag === "icon") {
    const Icon = icons[n.attrs!.name.split("-").map((p) => p[0].toUpperCase() + p.slice(1)).join("") as keyof typeof icons];
    return Icon ? <Icon className={`shrink-0 ${n.cls ?? "w-8 h-8"}`} style={style} strokeWidth={2.2} /> : null;
  }
  if (n.tag === "img") return <Img src={staticFile(n.attrs!.src)} className={n.cls} style={{ objectFit: "contain", ...style }} />;
  return React.createElement(n.tag, { ...attrs, className: n.cls, style }, text, ...(n.kids ?? []).map((k, i) => <El key={i} n={k} now={now} />), cursor);
};

/** What is wrong with a drawn page, in words the model understands: text cut off, hidden, on top of other text, out of its box. */
const faults = (box: HTMLElement, w: number, fit: number, floor?: number): string[] => {
  const page = box.parentElement!.getBoundingClientRect(), u = w / page.width, bad: string[] = [];
  if (fit < 0.8) bad.push(`the content is ${Math.round(100 / fit)} percent of the page: too big, everything had to be made smaller`);
  const all: { e: HTMLElement; r: DOMRect; t: string }[] = [];
  box.querySelectorAll<HTMLElement>("*").forEach((e) => {
    const own = [...e.childNodes].filter((c) => c.nodeType === 3 && c.textContent!.trim());
    if (!own.length || e.closest("[data-back]")) return;
    const g = document.createRange(); g.setStart(own[0], 0); g.setEnd(own[own.length - 1], own[own.length - 1].textContent!.length);
    const r = g.getBoundingClientRect();
    if (r.width > 1) all.push({ e, r, t: own.map((c) => c.textContent!.trim()).join(" ").slice(0, 30) });
  });
  const seen = (c: string) => { const m = c.match(/[\d.]+/g); return c !== "transparent" && !(m && m.length === 4 && +m[3] < 0.5) && !/\/ 0(\.[0-4]\d*)?\)/.test(c); };
  for (const { e, r, t } of all) {
    const small = parseFloat(getComputedStyle(e).fontSize);
    if (small < 11) bad.push(`"${t}" is only ${Math.round(small)} px: too small to read`);
    if (r.left < page.left - 4 / u || r.right > page.right + 4 / u || r.top < page.top - 4 / u) bad.push(`"${t}" runs out of the page`);
    if (floor && r.bottom > page.top + (floor + 14) / u) bad.push(`"${t}" ends at y ${Math.round((r.bottom - page.top) * u)}: the speaker hides it, text must end above y ${floor}`);
    for (let p: HTMLElement | null = e; p && p !== box; p = p.parentElement) {
      const c = getComputedStyle(p), q = p.getBoundingClientRect();
      const boxed = (seen(c.backgroundColor) || parseFloat(c.borderTopWidth) > 1) && c.webkitBackgroundClip !== "text";
      if ((boxed || c.overflow === "hidden") && (r.width > q.width + 6 / u || r.height > q.height + 14 / u)) { bad.push(`"${t}" is ${Math.round(r.width * u)} px wide but its box only ${Math.round(q.width * u)} px: it sticks out`); break; }
      if (boxed) break;
    }
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height * 0.7) as HTMLElement | null;
    if (hit && hit !== e && box.contains(hit) && !hit.contains(e) && !e.contains(hit)) {
      const c = getComputedStyle(hit);
      if (hit.tagName === "IMG" || (seen(c.backgroundColor) && +c.opacity > 0.4)) bad.push(`"${t}" is covered by "${hit.tagName === "IMG" ? "an object" : (hit.innerText || "").trim().split("\n")[0].slice(0, 30) || "another box"}"`);
    }
  }
  box.querySelectorAll<HTMLElement>("img").forEach((m) => {
    const q = m.getBoundingClientRect();
    for (const { e, r, t } of all) {
      if (parseFloat(getComputedStyle(e).fontSize) < 28) continue;
      const x = Math.min(q.right, r.right) - Math.max(q.left, r.left), y = Math.min(q.bottom, r.bottom) - Math.max(q.top, r.top);
      if (x > 0 && y > 0 && x * y > 0.25 * r.width * r.height) bad.push(`the big words "${t}" stand on an object and are hard to read: put them beside or below it`);
    }
  });
  for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
    const a = all[i].r, b = all[j].r, x = Math.min(a.right, b.right) - Math.max(a.left, b.left), y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    if (x > 0 && y > 0 && x * y > 0.3 * Math.min(a.width * a.height, b.width * b.height)) bad.push(`"${all[i].t}" and "${all[j].t}" lie on top of each other`);
  }
  return [...new Set(bad)].slice(0, 8);
};

/** Shown on a 360 x 640 phone-size page, three times enlarged; a design that is too big is made to fit. */
export const Html: React.FC<{ root: Node; t0: number; w?: number; h?: number; k?: number; check?: string; floor?: number }> = ({ root, t0, w = 360, h = 640, k = 3, check, floor }) => {
  const now = useCurrentFrame() / useVideoConfig().fps - t0;
  const ref = useRef<HTMLDivElement>(null);
  const page = root.kids?.length === 1 ? root.kids[0] : undefined; // its background stays full size when the rest is made to fit
  const [fit, setFit] = useState({ s: 1, x: 0, y: 0 });
  useLayoutEffect(() => {
    const box = ref.current;
    if (!box) return;
    // one text too wide for its box or the page: smaller letters (sizes without the moves of the animation)
    box.querySelectorAll<HTMLElement>("*").forEach((e) => {
      if (e.offsetWidth === undefined || ![...e.childNodes].some((c) => c.nodeType === 3 && c.textContent!.trim())) return;
      let room = w - 20;
      for (let p = e.parentElement; p && p !== box; p = p.parentElement) {
        const c = getComputedStyle(p);
        if (parseFloat(c.borderTopWidth) > 0 || !/^(transparent|rgba\(0, 0, 0, 0\))$/.test(c.backgroundColor)) { room = Math.min(room, p.clientWidth - 12); break; }
      }
      const wide = Math.max(e.offsetWidth, e.scrollWidth);
      if (room > 40 && wide > room + 1) e.style.fontSize = `${parseFloat(getComputedStyle(e).fontSize) * Math.max(0.4, room / wide)}px`;
    });
    let l = 0, t = 0, r = w, b = h;
    box.querySelectorAll<HTMLElement>("*").forEach((e) => {
      if (e.offsetWidth === undefined || (!e.childElementCount && !e.textContent && e.tagName !== "IMG")) return; // plain decoration may run out
      if (e.closest("[data-back]")) return;
      let x = 0, y = 0, p: HTMLElement | null = e;
      while (p && p !== box) { x += p.offsetLeft; y += p.offsetTop; p = p.offsetParent as HTMLElement | null; }
      l = Math.min(l, x); t = Math.min(t, y); r = Math.max(r, x + (e.childElementCount ? e.offsetWidth : Math.max(e.offsetWidth, e.scrollWidth))); b = Math.max(b, y + e.offsetHeight);
    });
    const s = Math.max(0.45, Math.min(1, w / (r - l), h / (b - t)));
    setFit((o) => (Math.abs(o.s - s) + Math.abs(o.x - l) + Math.abs(o.y - t) < 0.01 ? o : { s, x: l, y: t }));
  });
  useLayoutEffect(() => { if (check && ref.current) console.log(`CHECK ${check} ${JSON.stringify(faults(ref.current, w, fit.s, floor))}`); });
  // when the page is made smaller its background is drawn on its own at full size, and left out here
  const small = fit.s < 0.999 && page;
  const inner: Node = small ? { ...root, kids: [{ ...page, cls: (page.cls ?? "").split(" ").filter((c) => !/^(bg-|from-|via-|to-|border|shadow|rounded)/.test(c)).join(" "),
    style: Object.fromEntries(Object.entries(page.style ?? {}).filter(([n]) => !n.startsWith("background"))), kids: (page.kids ?? []).filter((c) => !c.attrs?.["data-back"]) }] } : root;
  return (
    <div style={{ width: w * k, height: h * k, position: "relative", fontSynthesis: "none", overflow: h === 150 ? "visible" : "hidden" }}>
      {fit.s < 0.999 && page && (
        <div style={{ position: "absolute", left: 0, top: 0, width: w, height: h, transformOrigin: "0 0", transform: `scale(${k})` }}>
          <El n={{ ...page, text: undefined, kids: (page.kids ?? []).filter((c) => c.attrs?.["data-back"]) }} now={now} />
        </div>
      )}
      <div ref={ref} style={{ position: "absolute", left: 0, top: 0, width: w, height: h, transformOrigin: "0 0", transform: `scale(${k}) translate(${(w - w * fit.s) / 2 - fit.x * fit.s}px, ${(h - h * fit.s) / 2 - fit.y * fit.s}px) scale(${fit.s})` }}>
        <El n={inner} now={now} />
      </div>
    </div>
  );
};
export const FONTS = ["Inter Tight:800", "Inter Tight:500", "Poppins:800", "Poppins:600", "Montserrat:900", "Montserrat:600", "Bangers:400", "Luckiest Guy:400", "Bebas Neue:400",
  "Archivo Black:400", "Outfit:800", "Outfit:500", "Space Grotesk:700", "Space Grotesk:500", "Sora:800", "Sora:600", "Baloo 2:600", "Permanent Marker:400", "Anton:400", "Kalam:700",
  "italic Kanit:800", "italic Kanit:500", "italic Instrument Serif:400", "italic Playfair Display:600"];
/** Waits until every font a design may use is there. */
export const useFonts = () => {
  const [handle] = useState(() => delayRender("design fonts"));
  const [ready, setReady] = useState(false);
  useEffect(() => {
    Promise.all([...FONTS, ...SIX_FONTS.map((f) => `${f}:400`)].map((f) => { const [n, w] = f.split(":"); const it = n.startsWith("italic "); return document.fonts.load(`${it ? "italic " : ""}${w} 40px "${n.replace("italic ", "")}"`); }))
      .then(() => { setReady(true); continueRender(handle); });
  }, [handle]);
  return ready;
};
export const Page: React.FC<{ root: Node; t0: number; bg?: string }> = ({ bg, ...p }) => (useFonts() ? <AbsoluteFill style={{ background: bg }}><Html {...p} /></AbsoluteFill> : null);

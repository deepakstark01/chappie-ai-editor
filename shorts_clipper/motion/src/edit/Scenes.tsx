import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { icon } from "./icons";
import { css, fit, Stack, useIn } from "./Text";
import type { Item, Look, Scene } from "./types";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const useNow = () => useCurrentFrame() / useVideoConfig().fps;
const useOut = (s: Scene, len = 0.2) => interpolate(useNow(), [s.t + s.d - len, s.t + s.d], [1, 0], clamp);

/** Full background in the look's colours, slowly alive. */
export const Backdrop: React.FC<{ look: Look; t: number; y?: number }> = ({ look, t, y = 42 }) => {
  const now = useNow() - t;
  const [a, b] = look.bg;
  const line = `color-mix(in srgb, ${look.bgInk} 13%, transparent)`;
  return (
    <AbsoluteFill className="overflow-hidden" style={{ background: `radial-gradient(120% 80% at 50% ${y}%, ${b}, ${a} 72%)` }}>
      {look.pattern === "glow" && (
        <AbsoluteFill style={{ transform: `scale(${1 + now * 0.05})` }}>
          <div className="absolute left-1/2 rounded-full" style={{ top: `${y}%`, width: 860, height: 860, translate: "-50% -50%", background: `radial-gradient(circle, transparent 41%, ${look.accent} 43%, color-mix(in srgb, ${look.accent} 45%, transparent) 50%, transparent 71%)`, opacity: 0.55 }} />
        </AbsoluteFill>
      )}
      {look.pattern === "grid" && (
        <AbsoluteFill style={{ inset: -200, backgroundImage: `linear-gradient(${line} 2px, transparent 2px), linear-gradient(90deg, ${line} 2px, transparent 2px)`, backgroundSize: "135px 135px", transform: `translateY(${now * 34}px)`, maskImage: "radial-gradient(circle at 50% 45%, #000 20%, transparent 78%)" }} />
      )}
      {look.pattern === "dots" && (
        <AbsoluteFill style={{ inset: -100, backgroundImage: `radial-gradient(${line} 9px, transparent 10px)`, backgroundSize: "52px 52px", transform: `translate(${now * 14}px, ${now * 14}px)` }} />
      )}
      {look.pattern === "rays" && (
        <div className="absolute left-1/2 top-[42%]" style={{ width: 3200, height: 3200, translate: "-50% -50%", rotate: `${now * 9}deg`, background: `repeating-conic-gradient(${line} 0 7deg, transparent 7deg 15deg)` }} />
      )}
      {look.pattern === "paper" && (
        <>
          <div className="absolute -right-40 -top-40 rounded-full" style={{ width: 520, height: 520, background: look.accent2, opacity: 0.5, transform: `translateY(${now * 26}px)` }} />
          <div className="absolute -bottom-52 -left-44 rounded-full" style={{ width: 700, height: 700, background: look.accent, opacity: 0.85, transform: `translateY(${-now * 26}px)` }} />
        </>
      )}
    </AbsoluteFill>
  );
};

const Tile: React.FC<{ it: Item; look: Look; size: number; tilt: number; on: "video" | "bg" }> = ({ it, look, size, tilt, on }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: f - Math.round((it.t - 0.08) * fps), fps, config: { damping: 13, stiffness: 190, mass: 0.7 } });
  const Icon = icon(it.icon);
  const float = Math.sin((f / fps) * 2.2 + tilt) * 5;
  const label = it.label.toUpperCase();
  return (
    <div className="flex flex-col items-center" style={{ gap: size * 0.1, opacity: Math.min(1, p * 2), transform: `translateY(${(1 - p) * 90 + float}px) scale(${0.5 + 0.5 * p}) rotate(${tilt * (1 - 0.6 * p)}deg)` }}>
      <div className="relative flex items-center justify-center overflow-hidden" style={{ width: size, height: size, borderRadius: size * 0.26, background: `linear-gradient(145deg, ${look.accent}, ${look.accent2})`, boxShadow: `0 ${size * 0.1}px ${size * 0.26}px rgba(0,0,0,.45), inset 0 2px 0 rgba(255,255,255,.45), inset 0 -8px 20px rgba(0,0,0,.18)` }}>
        <div className="absolute inset-x-0 top-0 h-1/2 bg-gradient-to-b from-white/30 to-transparent" />
        <Icon size={size * 0.56} color="#fff" strokeWidth={2.1} style={{ filter: "drop-shadow(0 4px 8px rgba(0,0,0,.35))" }} />
      </div>
      {label && (
        <div className="whitespace-nowrap rounded-full" style={{ ...css(look.big), fontStyle: "normal", fontSize: fit(label, look.big, size * 0.2, size * 1.25), lineHeight: 1, padding: "0.4em 0.75em", color: on === "bg" ? look.bg[0] : "#0b0b0f", background: on === "bg" ? look.bgInk : "#fff", boxShadow: "0 8px 20px rgba(0,0,0,.3)" }}>{label}</div>
      )}
    </div>
  );
};

const Screen: React.FC<{ s: Scene; look: Look }> = ({ s, look }) => {
  const now = useNow();
  const p = interpolate(now, [s.t, s.t + 0.3], [0, 1], { ...clamp, easing: Easing.bezier(0.7, 0, 0.2, 1) });
  const q = interpolate(now, [s.t + s.d - 0.22, s.t + s.d], [0, 1], { ...clamp, easing: Easing.in(Easing.cubic) });
  const clip = (s.variant ?? 0) % 3 === 0 ? `circle(${p * 125 * (1 - q)}% at 50% 45%)` : (s.variant ?? 0) % 3 === 1 ? `inset(${(1 - p) * 100}% 0 ${q * 100}% 0)` : `inset(0 ${q * 100}% 0 ${(1 - p) * 100}%)`;
  const items = s.items ?? [];
  const size = items.length >= 3 ? 236 : items.length === 2 ? 320 : 400;
  return (
    <AbsoluteFill style={{ clipPath: clip }}>
      <Backdrop look={look} t={s.t} />
      <AbsoluteFill className="flex flex-col items-center justify-center" style={{ gap: 110, paddingBottom: 200, transform: `scale(${1 + (now - s.t) * 0.018})` }}>
        {items.length > 0 && <div className="flex items-start justify-center" style={{ gap: size * 0.3 }}>{items.map((it, i) => <Tile key={i} it={it} look={look} size={size} tilt={i % 2 ? 7 : -7} on="bg" />)}</div>}
        <Stack words={s.words} look={look} size={items.length ? 150 : 220} max={940} on="bg" accent align={1} />
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const Focus: React.FC<{ s: Scene; look: Look }> = ({ s, look }) => {
  const o = useOut(s);
  const now = useNow();
  return (
    <AbsoluteFill className="flex items-center justify-center" style={{ opacity: o, paddingBottom: 260, transform: `scale(${1 + (now - s.t) * 0.022})`, filter: o < 1 ? `blur(${(1 - o) * 14}px)` : undefined }}>
      <Stack words={s.words} look={look} size={230} max={960} on="video" accent align={1} />
    </AbsoluteFill>
  );
};

const Stat: React.FC<{ s: Scene; look: Look }> = ({ s, look }) => {
  const o = useOut(s);
  const p = useIn(s.t, 0.8);
  const raw = s.number ?? "";
  const text = raw.replace(/\d[\d,]*(\.\d+)?/, (m) => {
    const n = parseFloat(m.replace(/,/g, "")), dec = (m.split(".")[1] ?? "").length;
    return (n * p).toLocaleString("en-IN", { minimumFractionDigits: dec, maximumFractionDigits: dec, useGrouping: m.includes(",") });
  });
  return (
    <AbsoluteFill className="flex flex-col items-center justify-center" style={{ opacity: o, paddingBottom: 260, gap: 20 }}>
      <div className="whitespace-nowrap tabular-nums" style={{ ...css(look.big), fontSize: fit(raw, look.big, 330, 940), color: look.accent, lineHeight: 1, letterSpacing: "-0.03em", textShadow: "0 10px 50px rgba(0,0,0,.6)" }}>{text}</div>
      <Stack words={s.words.map((w) => ({ ...w, key: false }))} look={look} size={170} max={900} on="video" />
    </AbsoluteFill>
  );
};

const Objects: React.FC<{ s: Scene; look: Look }> = ({ s, look }) => {
  const o = useOut(s);
  const items = s.items ?? [];
  return (
    <AbsoluteFill style={{ opacity: o, transform: `translateY(${(1 - o) * 40}px)` }}>
      <div className="absolute inset-x-0 flex items-start justify-between px-[70px]" style={{ top: s.top ?? 1445, justifyContent: items.length === 1 ? "center" : "space-between" }}>
        {items.map((it, i) => <Tile key={i} it={it} look={look} size={190} tilt={i % 2 ? 8 : -8} on="video" />)}
      </div>
    </AbsoluteFill>
  );
};

const Warning: React.FC<{ s: Scene; look: Look }> = ({ s, look }) => {
  const now = useNow() - s.t;
  const o = useOut(s);
  const p = useIn(s.t, 0.3);
  const Icon = icon("triangle-alert");
  const pulse = 0.55 + 0.45 * Math.cos(now * 9);
  const stripe = `repeating-linear-gradient(-45deg, #FFD400 0 38px, #111 38px 76px)`;
  return (
    <AbsoluteFill style={{ opacity: o }}>
      <AbsoluteFill style={{ boxShadow: `inset 0 0 ${200 + pulse * 120}px ${40 + pulse * 40}px rgba(230,0,20,${0.55 * p})` }} />
      <div className="absolute -inset-x-10 flex flex-col items-stretch" style={{ top: s.top ?? 1430, transform: `translateX(${(1 - p) * -1200}px) rotate(-2.5deg)`, boxShadow: "0 20px 60px rgba(0,0,0,.5)" }}>
        <div className="h-[26px]" style={{ background: stripe, backgroundPositionX: now * 90 }} />
        <div className="flex items-center justify-center gap-9 bg-[#111] py-6">
          <Icon size={104} color="#FFD400" strokeWidth={2.4} style={{ scale: `${1 + pulse * 0.08}` }} />
          <div className="whitespace-nowrap uppercase text-[#FFD400]" style={{ ...css(look.big), fontSize: fit(s.words.map((w) => w.text).join(" ").toUpperCase(), look.big, 118, 700), lineHeight: 1 }}>{s.words.map((w) => w.text).join(" ")}</div>
        </div>
        <div className="h-[26px]" style={{ background: stripe, backgroundPositionX: -now * 90 }} />
      </div>
    </AbsoluteFill>
  );
};

/** Drawn under the cut-out speaker: new background, the word half hidden by the head. */
export const Behind: React.FC<{ s: Scene; look: Look }> = ({ s, look }) => {
  const key = s.words.find((w) => w.key) ?? s.words[0];
  const text = look.upper ? key.text.toUpperCase() : key.text;
  const size = fit(text, look.big, 330, 1000, look.tracking);
  const p = useIn(key.t - 0.06, 0.4);
  const base = s.top ?? 520; // line where the head starts
  return (
    <AbsoluteFill>
      <Backdrop look={look} t={s.t} y={30} />
      <div className="absolute inset-x-0 text-center whitespace-nowrap" style={{ ...css(look.big), fontSize: size, lineHeight: 1, letterSpacing: `${look.tracking}em`, color: look.accent, top: Math.max(90, base - size * 0.74), opacity: p, transform: `translateY(${(1 - p) * 160}px) scale(${1 + (useNow() - s.t) * 0.02})`, textShadow: `0 0 70px color-mix(in srgb, ${look.accent} 55%, transparent)` }}>{text}</div>
    </AbsoluteFill>
  );
};

const Cursor: React.FC<{ from: number; click: number }> = ({ from, click }) => {
  const now = useNow();
  const p = interpolate(now, [from, click], [0, 1], { ...clamp, easing: Easing.bezier(0.3, 0, 0.1, 1) });
  const press = interpolate(now, [click - 0.06, click, click + 0.12], [1, 0.78, 1], clamp);
  return (
    <svg className="absolute" width={74} height={74} viewBox="0 0 24 24" style={{ right: 26 - (1 - p) * 210, bottom: -34 - (1 - p) * 150, scale: `${press}`, filter: "drop-shadow(0 8px 10px rgba(0,0,0,.5))" }}>
      <path d="M5 2.5 L19.5 11.5 L12.7 13 L9.2 19.5 Z" fill="#fff" stroke="#111" strokeWidth={1.4} strokeLinejoin="round" />
    </svg>
  );
};

/** Endings: six kinds, drawn in the look of the video. */
const Cta: React.FC<{ s: Scene; look: Look }> = ({ s, look }) => {
  const now = useNow() - s.t;
  const p = useIn(s.t, 0.42);
  const click = 0.95;
  const done = now >= click;
  const line = s.words.map((w) => w.text).join(" ");
  const handle = s.handle ?? "";
  const small = { ...css(look.small), fontStyle: "normal" as const, lineHeight: 1.1 };
  const big = { ...css(look.big), lineHeight: 1.05, letterSpacing: `${look.tracking}em` };
  const bump = done ? 1 + 0.16 * Math.exp(-(now - click) * 7) * Math.cos((now - click) * 20) : 1;
  const card: React.CSSProperties = { background: `linear-gradient(160deg, ${look.bg[1]}, ${look.bg[0]})`, color: look.bgInk, boxShadow: `0 24px 60px rgba(0,0,0,.5), inset 0 0 0 2px color-mix(in srgb, ${look.bgInk} 16%, transparent)` };
  const wrap = (child: React.ReactNode) => (
    <div className="absolute inset-x-0 flex justify-center" style={{ top: 1450, opacity: p, transform: `translateY(${(1 - p) * 60}px) scale(${0.94 + 0.06 * p})`, filter: `blur(${(1 - p) * 10}px)` }}>{child}</div>
  );
  if (s.kind === "comment") {
    const Send = icon("send-horizontal");
    const n = Math.floor(interpolate(now, [0.3, 0.3 + Math.min(1, line.length * 0.045)], [0, line.length], clamp));
    return wrap(
      <div className="flex items-center gap-6 rounded-full py-5 pl-6 pr-5" style={{ ...card, width: 860 }}>
        <div className="flex size-[84px] shrink-0 items-center justify-center rounded-full text-white" style={{ ...big, letterSpacing: 0, fontSize: 42, background: `linear-gradient(145deg, ${look.accent}, ${look.accent2})` }}>{(handle.replace("@", "")[0] ?? "?").toUpperCase()}</div>
        <div className="flex-1 whitespace-nowrap text-left" style={{ ...small, fontSize: fit(line, look.small, 50, 530) }}>{line.slice(0, n)}<span style={{ color: look.accent, opacity: Math.floor(now * 3.4) % 2 ? 0 : 1 }}>|</span></div>
        <div className="flex size-[84px] shrink-0 items-center justify-center rounded-full" style={{ background: n >= line.length ? look.accent : `color-mix(in srgb, ${look.bgInk} 14%, transparent)` }}><Send size={42} color="#fff" /></div>
      </div>);
  }
  if (s.kind === "like") {
    const Heart = icon("heart");
    const q = interpolate(now, [click, click + 0.55], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
    return wrap(
      <div className="flex items-center gap-10">
        <div className="relative">
          {done && Array.from({ length: 10 }, (_, i) => (
            <div key={i} className="absolute left-1/2 top-1/2 h-[10px] w-[34px] rounded-full" style={{ background: i % 2 ? look.accent : look.accent2, opacity: 1 - q, transform: `translate(-50%,-50%) rotate(${i * 36}deg) translateX(${70 + q * 80}px) scaleX(${1 - q * 0.7})` }} />
          ))}
          <Heart size={170} color={done ? look.accent : "#fff"} fill={done ? look.accent : "rgba(255,255,255,.12)"} strokeWidth={1.8} style={{ scale: `${bump}`, filter: "drop-shadow(0 10px 22px rgba(0,0,0,.55))" }} />
        </div>
        <div className="whitespace-nowrap" style={{ ...big, color: look.ink, fontSize: fit(look.upper ? line.toUpperCase() : line, look.big, 92, 640, look.tracking), textShadow: "0 4px 24px rgba(0,0,0,.75)" }}>{look.upper ? line.toUpperCase() : line}</div>
      </div>);
  }
  if (s.kind === "profile") {
    const Check = icon("check");
    return wrap(
      <div className="relative flex items-center gap-7 rounded-[44px] p-7" style={{ ...card, width: 880 }}>
        <div className="flex size-[132px] shrink-0 items-center justify-center rounded-full p-[7px]" style={{ background: `conic-gradient(from ${now * 160}deg, ${look.accent}, ${look.accent2}, ${look.accent})` }}>
          <div className="flex size-full items-center justify-center rounded-full" style={{ ...big, letterSpacing: 0, fontSize: 62, background: look.bg[0], color: look.bgInk }}>{(handle.replace("@", "")[0] ?? "?").toUpperCase()}</div>
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-2 text-left">
          <div className="whitespace-nowrap" style={{ ...small, opacity: 0.75, fontSize: fit(line, look.small, 38, 400) }}>{line}</div>
          <div className="whitespace-nowrap" style={{ ...big, fontSize: fit(handle, look.big, 56, 400, look.tracking) }}>{handle}</div>
        </div>
        <div className="flex h-[92px] w-[228px] shrink-0 items-center justify-center gap-2 rounded-full" style={{ ...small, fontSize: 40, scale: `${bump}`, color: done ? look.bgInk : "#fff", background: done ? `color-mix(in srgb, ${look.bgInk} 14%, transparent)` : look.accent }}>{done ? <><Check size={44} strokeWidth={3} /> Done</> : "Follow"}</div>
        <Cursor from={s.t + 0.35} click={s.t + click} />
      </div>);
  }
  if (s.kind === "share" || s.kind === "save") {
    const Ic = icon(s.kind === "share" ? "send" : "bookmark");
    const fly = s.kind === "share" ? interpolate(now, [click, click + 0.6], [0, 1], { ...clamp, easing: Easing.in(Easing.cubic) }) : 0;
    return wrap(
      <div className="flex items-center gap-9">
        <div className="flex size-[170px] items-center justify-center rounded-[50px]" style={{ background: `linear-gradient(145deg, ${look.accent}, ${look.accent2})`, scale: `${bump}`, boxShadow: "0 20px 50px rgba(0,0,0,.45), inset 0 2px 0 rgba(255,255,255,.4)" }}>
          <Ic size={92} color="#fff" fill={s.kind === "save" && done ? "#fff" : "none"} strokeWidth={2} style={{ transform: `translate(${fly * 260}px, ${-fly * 260}px)`, opacity: 1 - fly }} />
        </div>
        <div className="whitespace-nowrap" style={{ ...big, color: look.ink, fontSize: fit(look.upper ? line.toUpperCase() : line, look.big, 92, 640, look.tracking), textShadow: "0 4px 24px rgba(0,0,0,.75)" }}>{look.upper ? line.toUpperCase() : line}</div>
      </div>);
  }
  const words = line.split(" ");
  const longest = words.reduce((k, w, i) => (w.length > words[k].length ? i : k), 0);
  return (
    <div className="absolute inset-x-0 flex justify-center" style={{ top: 1430 }}>
      <Stack words={words.map((text, i) => ({ text, t: s.t + 0.1 + i * 0.11, key: i === longest }))} look={{ ...look, ratio: Math.max(look.ratio, 0.5) }} size={150} max={900} on="video" accent align={1} />
    </div>
  );
};

export const SceneView: React.FC<{ s: Scene; look: Look }> = ({ s, look }) =>
  s.type === "screen" ? <Screen s={s} look={look} /> : s.type === "focus" ? <Focus s={s} look={look} /> : s.type === "stat" ? <Stat s={s} look={look} />
  : s.type === "objects" ? <Objects s={s} look={look} /> : s.type === "warning" ? <Warning s={s} look={look} /> : s.type === "cta" ? <Cta s={s} look={look} /> : null;

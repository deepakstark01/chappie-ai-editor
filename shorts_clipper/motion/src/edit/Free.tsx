import React from "react";
import { AbsoluteFill, Easing, interpolate, random, Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { css, fit } from "./Text";
import type { FreeScene, Look, Scene } from "./types";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const out = Easing.bezier(0.16, 1, 0.3, 1);
const mixc = (c: string, p: number) => `color-mix(in srgb, ${c} ${p}%, transparent)`;

const camera = (kind: string, p: number, now: number) => {
  const e = Easing.out(Easing.quad)(p);
  switch (kind) {
    case "pull": return `translateZ(${200 - 240 * e}px)`;
    case "left": return `translateX(${70 - 140 * p}px) rotateY(${7 - 14 * p}deg)`;
    case "right": return `translateX(${-70 + 140 * p}px) rotateY(${-7 + 14 * p}deg)`;
    case "up": return `translateY(${-60 + 120 * p}px) rotateX(${6 - 10 * p}deg)`;
    case "roll": return `translateZ(${120 * e}px) rotateZ(${-4 + 6 * p}deg)`;
    case "orbit": return `rotateY(${Math.sin(now * 1.5 - 1) * 12}deg) rotateX(${Math.cos(now * 1.2) * 4}deg)`;
    default: return `translateZ(${-60 + 260 * e}px)`;
  }
};

const Back: React.FC<{ f: FreeScene; now: number; seed: string }> = ({ f, now, seed }) => {
  const { style, light } = f.bg;
  const a = f.bg.from, b = f.bg.to;
  const N = (n: number) => Array.from({ length: n }, (_, i) => i);
  const r = (k: string) => random(`${seed}${k}`);
  return (
    <AbsoluteFill className="overflow-hidden" style={{ background: `radial-gradient(110% 70% at ${35 + r("cx") * 30}% ${30 + r("cy") * 20}%, ${mixc(light, 42)}, transparent 62%), linear-gradient(${150 + r("ang") * 60}deg, ${b}, ${a} 75%)` }}>
      {style === "floor" && (
        <div className="absolute inset-x-[-60%] bottom-[-14%] h-[62%]" style={{ perspective: 700 }}>
          <div className="absolute inset-0" style={{ transform: "rotateX(68deg)", transformOrigin: "50% 0%", backgroundImage: `linear-gradient(${mixc(light, 75)} 4px, transparent 4px), linear-gradient(90deg, ${mixc(light, 75)} 4px, transparent 4px)`, backgroundSize: "150px 150px", backgroundPositionY: now * 210, maskImage: "linear-gradient(transparent, #000 45%)", height: "220%" }} />
        </div>
      )}
      {style === "beams" && N(6).map((i) => (
        <div key={i} className="absolute top-[-20%] h-[150%]" style={{ left: `${i * 19 - 8 + Math.sin(now * 0.7 + i * 2) * 5}%`, width: 90 + r(`w${i}`) * 150, rotate: `${18 + Math.sin(now * 0.5 + i) * 5}deg`, background: `linear-gradient(${mixc(light, 38)}, transparent 80%)`, filter: "blur(26px)", mixBlendMode: "screen" }} />
      ))}
      {style === "rings" && N(6).map((i) => {
        const q = ((i / 6 + now * 0.22) % 1);
        return <div key={i} className="absolute left-1/2 top-[42%] rounded-full" style={{ width: 2100 * q, height: 2100 * q, translate: "-50% -50%", border: `${3 + 9 * (1 - q)}px solid ${light}`, opacity: 0.75 * (1 - q), boxShadow: `0 0 60px ${mixc(light, 50)}, inset 0 0 60px ${mixc(light, 35)}` }} />;
      })}
      {style === "tunnel" && N(9).map((i) => {
        const q = ((i / 9 + now * 0.3) % 1) ** 2;
        return <div key={i} className="absolute left-1/2 top-[44%]" style={{ width: 1900 * q, height: 2900 * q, translate: "-50% -50%", rotate: `${i * 4 + now * 14}deg`, borderRadius: 90 * q, border: `${2 + 14 * q}px solid ${mixc(light, 70)}`, opacity: Math.min(1, q * 5) * (1 - q) * 1.4 }} />;
      })}
      {style === "waves" && N(5).map((i) => (
        <svg key={i} className="absolute left-0 w-full" viewBox="0 0 1080 400" height={400} style={{ bottom: 40 + i * 190, opacity: 0.6 - i * 0.09 }}>
          <path d={`M0 200 ${N(28).map((k) => `L${k * 40} ${200 + Math.sin(k * 0.42 + now * (1.6 + i * 0.3) + i) * (50 + i * 12)}`).join(" ")}`} fill="none" stroke={light} strokeWidth={5} style={{ filter: `drop-shadow(0 0 16px ${light})` }} />
        </svg>
      ))}
      {style === "rays" && (
        <div className="absolute left-1/2 top-[42%]" style={{ width: 3300, height: 3300, translate: "-50% -50%", rotate: `${now * 14}deg`, background: `repeating-conic-gradient(${mixc(light, 26)} 0 6deg, transparent 6deg 15deg)`, maskImage: "radial-gradient(circle, #000 8%, transparent 52%)" }} />
      )}
      {(style === "dust" || style === "beams" || style === "floor" || style === "clean") && N(style === "dust" ? 46 : 16).map((i) => {
        const s = 5 + r(`s${i}`) ** 3 * (style === "dust" ? 46 : 20);
        const y = (r(`y${i}`) * 2100 - now * (40 + s * 5)) % 2100;
        return <div key={i} className="absolute rounded-full" style={{ width: s, height: s, left: r(`x${i}`) * 1080 + Math.sin(now + i) * 20, top: y < -60 ? y + 2100 : y, background: light, opacity: 0.25 + r(`o${i}`) * 0.5, filter: `blur(${s > 24 ? 7 : 1}px)`, boxShadow: `0 0 ${s * 2}px ${light}` }} />;
      })}
      <AbsoluteFill style={{ background: "radial-gradient(90% 62% at 50% 44%, transparent 45%, rgba(0,0,0,.62))" }} />
    </AbsoluteFill>
  );
};

const arrive = (kind: string, t: number, start: number, big = 1) => {
  const q = interpolate(t, [start, start + (kind === "slam" ? 0.2 : 0.46)], [0, 1], { ...clamp, easing: kind === "slam" ? Easing.in(Easing.quad) : out });
  const k = 1 - q;
  const x = t - start;
  const bounce = x > 0 ? Math.exp(-7 * x) * Math.sin(17 * x) : 0;
  const far = 900 * big;
  const map: Record<string, string> = {
    drop: `translateY(${-far * k + bounce * 50}px) rotateZ(${k * -18}deg)`,
    left: `translateX(${-far * k}px) rotateY(${k * 70}deg)`,
    right: `translateX(${far * k}px) rotateY(${-k * 70}deg)`,
    rise: `translateY(${far * k}px) scale(${0.7 + 0.3 * q})`,
    spin: `scale(${0.2 + 0.8 * q}) rotateY(${k * 400}deg)`,
    zoom: `scale(${0.1 + 0.9 * q + bounce * 0.16})`,
    slam: `scale(${1 + 2.2 * k - bounce * 0.12})`,
    flip: `rotateX(${k * 110}deg) translateY(${k * 160}px)`,
  };
  return { transform: map[kind] ?? map.zoom, opacity: interpolate(t, [start, start + 0.12], [0, 1], clamp), blur: k * (kind === "zoom" || kind === "spin" || kind === "flip" ? 10 : 26), q };
};

const act = (kind: string, x: number, i: number) => {
  if (x <= 0) return "";
  const s = Math.min(1, x * 3);
  switch (kind) {
    case "shake": return `translate(${Math.sin(x * 46) * 9 * s}px, ${Math.cos(x * 53) * 7 * s}px) rotate(${Math.sin(x * 39) * 2.2 * s}deg)`;
    case "swing": return `rotate(${Math.sin(x * 3.4) * 10 * s}deg)`;
    case "pulse": return `scale(${1 + 0.07 * Math.max(0, Math.sin(x * 9)) * s})`;
    case "glitch": return Math.floor(x * 14) % 4 === 0 ? `translateX(${(random(`g${Math.floor(x * 14)}${i}`) - 0.5) * 70}px) skewX(${(random(`k${Math.floor(x * 14)}`) - 0.5) * 18}deg)` : "";
    case "spin": return `rotateY(${x * 130}deg)`;
    case "sink": return `translateY(${x * x * 45}px) rotate(${x * 7}deg)`;
    case "burst": return `scale(${1 + 0.35 * Math.exp(-5 * x) * Math.sin(16 * x)})`;
    default: return `translateY(${Math.sin(x * 2.1 + i) * 16 * s}px) rotateY(${Math.sin(x * 1.6 + i) * 16}deg) rotateZ(${Math.sin(x * 1.2 + i) * 3}deg)`;
  }
};

const Things: React.FC<{ f: FreeScene; now: number; part: "all" | "objects" | "text"; look: Look; t0: number }> = ({ f, now, part, look, t0 }) => {
  const light = f.bg.light;
  return (
    <>
      {part !== "text" && [...f.objects].sort((a, b) => a.depth - b.depth).map((o, i) => {
        const px = (o.size / 100) * 1080;
        const start = Math.max(0.02, o.t - t0 - 0.12);
        const a = arrive(o.enter, now, start);
        const x = now - start - 0.42;
        const ghost = o.after === "glitch" && x > 0 && Math.floor(x * 14) % 4 === 0;
        return (
          <div key={i} className="absolute" style={{ left: `${o.x}%`, top: `${o.y}%`, width: px, height: px, marginLeft: -px / 2, marginTop: -px / 2, transform: `translateZ(${o.depth * 55}px)` }}>
            <div className="absolute left-1/2 top-1/2 rounded-full" style={{ width: px * 1.5, height: px * 1.5, translate: "-50% -50%", background: `radial-gradient(circle, ${mixc(light, 48)}, transparent 62%)`, opacity: a.q }} />
            {o.after === "burst" && x > -0.42 && Array.from({ length: 12 }, (_, k) => {
              const q = interpolate(now, [start + 0.1, start + 0.75], [0, 1], { ...clamp, easing: out });
              return <div key={k} className="absolute left-1/2 top-1/2 rounded-full" style={{ width: px * 0.16, height: 12, marginTop: -6, background: light, opacity: 1 - q, transform: `rotate(${k * 30}deg) translateX(${px * (0.35 + q * 0.5)}px) scaleX(${1 - q * 0.8})`, transformOrigin: "0 50%" }} />;
            })}
            <div className="absolute inset-0" style={{ transform: `perspective(1300px) ${a.transform}`, opacity: a.opacity, filter: a.blur > 0.4 ? `blur(${a.blur}px)` : undefined }}>
              <div className="absolute inset-0" style={{ transform: `perspective(1300px) rotateZ(${o.tilt}deg) ${act(o.after, x, i)}` }}>
                {o.file.includes("stop_sign") && <div className="absolute inset-0 z-10 flex items-center justify-center text-white" style={{ fontFamily: '"Anton"', fontSize: px * 0.31, letterSpacing: "0.02em", paddingBottom: px * 0.02, textShadow: "0 6px 14px rgba(0,0,0,.35)" }}>STOP</div>}
                {ghost && <Img src={staticFile(o.file)} className="absolute inset-0 size-full" style={{ transform: "translateX(22px)", opacity: 0.7, filter: "sepia(1) saturate(9) hue-rotate(300deg)" }} />}
                <Img src={staticFile(o.file)} className="absolute inset-0 size-full" style={{ filter: `drop-shadow(0 ${px * 0.07}px ${px * 0.07}px rgba(0,0,0,.55)) drop-shadow(0 0 ${px * 0.05}px ${mixc(light, 45)})` }} />
              </div>
            </div>
          </div>
        );
      })}
      {part !== "objects" && f.text.map((t0_, i) => {
        // measured with the real font; room for the camera coming closer
        const longest = t0_.stack ? t0_.words.map((w) => w.text).sort((a, b) => fit(a, look.big, 100, 500, look.tracking) - fit(b, look.big, 100, 500, look.tracking))[0] : t0_.words.map((w) => w.text).join("  ");
        const t = { ...t0_, px: fit(longest, look.big, t0_.px, 720, look.tracking) };
        return (
        <div key={`t${i}`} className={`absolute flex w-[1040px] items-center justify-center ${t.stack ? "flex-col" : "flex-row"}`} style={{ left: `${t.x}%`, top: `${t.y}%`, translate: "-50% -50%", columnGap: t.px * 0.24, rowGap: t.px * 0.02, transform: "translateZ(90px)" }}>
          {t.words.map((w, k) => {
            const start = Math.max(0.02, w.t - t0 - 0.08);
            const a = arrive(t.enter, now, start, 0.35);
            const depth = Math.max(5, Math.round(t.px / 16));
            const dark = `color-mix(in srgb, ${light} 45%, #000)`;
            const st: React.CSSProperties =
              t.style === "3d" ? { color: "#fff", textShadow: `${Array.from({ length: depth }, (_, d) => `${(d + 1) * 0.6}px ${d + 1}px 0 ${dark}`).join(",")}, 0 ${depth * 2.4}px ${depth * 2.4}px rgba(0,0,0,.6)` }
              : t.style === "outline" ? { color: "transparent", WebkitTextStroke: `${Math.max(4, t.px / 34)}px ${light}`, filter: `drop-shadow(0 0 14px ${mixc(light, 70)}) drop-shadow(0 6px 14px rgba(0,0,0,.7))` }
              : t.style === "metal" ? { backgroundImage: `linear-gradient(180deg,#fff 15%,${light} 48%,${dark} 54%,#fff 98%)`, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent", filter: "drop-shadow(0 8px 18px rgba(0,0,0,.7))" }
              : t.style === "glow" ? { color: "#fff", textShadow: `0 0 18px ${light}, 0 0 60px ${light}, 0 6px 20px rgba(0,0,0,.6)` }
              : t.style === "box" ? { color: "#0a0a0f", background: light, padding: "0.06em 0.18em 0.1em", borderRadius: t.px * 0.12, boxShadow: "0 14px 36px rgba(0,0,0,.5)" }
              : { color: k % 2 ? light : "#fff", textShadow: "0 6px 26px rgba(0,0,0,.7)" };
            return (
              <span key={k} className="inline-block" style={{ transform: a.transform, opacity: a.opacity, filter: a.blur > 0.4 ? `blur(${a.blur * 0.6}px)` : undefined }}>
                <span className="inline-block whitespace-nowrap" style={{ ...css(look.big), fontSize: t.px, lineHeight: 1.04, letterSpacing: `${Math.max(-0.035, look.tracking)}em`, ...st }}>{w.text}</span>
              </span>
            );
          })}
        </div>
        );
      })}
    </>
  );
};

/** A scene composed by Gemma. part: "back" goes behind the cut-out speaker, "front" over everything. */
export const Free: React.FC<{ s: Scene; look: Look; part: "back" | "front" }> = ({ s, look, part }) => {
  const now = useCurrentFrame() / useVideoConfig().fps - s.t;
  const f = s.free;
  if (!f) return null;
  const cut = s.mode === "cutout", full = s.mode === "full";
  if (part === "back" && !cut) return null;
  const p = Math.max(0, Math.min(1, now / s.d));
  const inn = interpolate(now, [0, 0.22], [0, 1], { ...clamp, easing: out });
  const end = interpolate(now, [s.d - 0.2, s.d], [0, 1], { ...clamp, easing: Easing.in(Easing.quad) });
  const whip = full ? (1 - inn) * 60 : 0;
  const hit = f.objects.filter((o) => o.enter === "slam" || o.enter === "drop").map((o) => now - Math.max(0.02, o.t - s.t - 0.12) - 0.2).filter((x) => x > 0 && x < 0.4)[0];
  const jolt = hit === undefined ? "" : `translate(${Math.sin(hit * 80) * 14 * (1 - hit / 0.4)}px, ${Math.cos(hit * 70) * 12 * (1 - hit / 0.4)}px)`;
  const stage = (
    <AbsoluteFill style={{ perspective: 1500, perspectiveOrigin: "50% 45%", transform: jolt }}>
      <AbsoluteFill style={{ transformStyle: "preserve-3d", transform: camera(f.camera, p, now) }}>
        <Things f={f} now={now} look={look} t0={s.t} part={cut ? (part === "back" ? "objects" : "text") : "all"} />
      </AbsoluteFill>
    </AbsoluteFill>
  );
  return (
    <AbsoluteFill style={full ? { transform: `translateY(${whip * 18 * (1 - inn)}px) scale(${1.25 - 0.25 * inn + end * 0.18})`, opacity: Math.min(inn * 2.5, 1 - end), filter: whip + end > 0.02 ? `blur(${whip * 0.4 + end * 18}px)` : undefined } : { opacity: part === "back" ? 1 : 1 - end }}>
      {(full || part === "back") && <Back f={f} now={now} seed={`${s.t}`} />}
      {s.mode === "over" && <AbsoluteFill style={{ opacity: Math.min(1, inn), background: `radial-gradient(75% 48% at 50% 46%, ${mixc(f.bg.light, 26)}, transparent 75%)` }} />}
      {stage}
    </AbsoluteFill>
  );
};

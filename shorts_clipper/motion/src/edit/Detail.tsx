import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame } from "remotion";
import { icons } from "lucide-react";
import { DetailDesign, type Design } from "./DetailDesigns";
import { useFonts } from "./Html";

type Item = { icon: string; value?: string; label: string; t: number; low?: boolean };
export type DetailData = { kind: "spec" | "meter" | "points" | "badge"; d: number; h: number; paper: "dark" | "light" | "solid"; accent: string; accent2: string; font: string; weight: number; italic?: boolean;
  title: string; items: Item[]; src?: string; source?: string; design?: "panel" | Design };

const c = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const pen = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
const PAPER = { dark: { bg: "#0b0c11", ink: "#ffffff", soft: "rgba(255,255,255,.72)", tile: "rgba(255,255,255,.075)", line: "rgba(255,255,255,.14)" }, light: { bg: "#f6f4ee", ink: "#14151b", soft: "rgba(20,21,27,.7)", tile: "#ffffff", line: "rgba(20,21,27,.1)" } };

/** Details in the upper part of a short, over the whole width; the speaker moves down with it (details.py, video_edit.py: the same curve). */
export const Detail: React.FC<DetailData> = (p) => {
  const f = useCurrentFrame(), now = f / 30;
  if (!useFonts()) return null;
  if (p.design && p.design !== "panel") return <DetailDesign {...p} design={p.design} />;
  const P = p.paper === "light" ? PAPER.light : PAPER.dark;
  const bg = p.paper === "solid" ? `radial-gradient(120% 130% at 80% 0%, ${p.accent2}, #0b0c11 78%)` : p.paper === "light" ? P.bg : `radial-gradient(90% 90% at 85% 0%, ${p.accent}38, transparent 70%), ${P.bg}`;
  const hot = p.paper === "light" ? p.accent2 : p.accent; // figures on light paper need the deeper of the two
  const face: React.CSSProperties = { fontFamily: `"${p.font}"`, fontWeight: p.weight, fontStyle: p.italic ? "italic" : "normal" };
  const sans: React.CSSProperties = { fontFamily: '"Inter Tight"' };
  const fit = (s: string, max: number, room: number) => {
    if (!pen) return max;
    pen.font = `${p.italic ? "italic " : ""}${p.weight} 100px "${p.font}"`;
    return Math.min(max, (room * 96) / Math.max(1, pen.measureText(s).width));
  };
  const ease = (x: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
  const e = Math.min(ease(now / 0.35), ease((p.d - now) / 0.35));
  const pop = (t: number) => spring({ frame: f - Math.round(t * 30), fps: 30, config: { damping: 15, stiffness: 170, mass: 0.7 } });
  const count = (s: string, t: number) => { // the first figure counts up, everything else stays as written
    const m = s.match(/^(\D*)(\d+(?:\.\d+)?)(.*)$/);
    if (!m || m[2].length > 5) return s;
    const dec = (m[2].split(".")[1] ?? "").length, u = interpolate(now - t, [0.05, 0.8], [0, 1], { ...c, easing: Easing.out(Easing.cubic) });
    return `${m[1]}${(parseFloat(m[2]) * u).toFixed(dec)}${m[3]}`;
  };
  const Icon: React.FC<{ n: string; size: number; color: string; fill?: string }> = ({ n, size, color }) => { const I = icons[n as keyof typeof icons] ?? icons.Sparkles; return <I size={size} strokeWidth={2.2} color={color} />; };
  const n = p.items.length, picH = 350;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: p.h, overflow: "hidden", background: bg, transform: `translateY(${(e - 1) * 108}%)`, boxShadow: "0 10px 40px rgba(0,0,0,.55)" }}>
        <div style={{ position: "absolute", left: 0, bottom: 0, height: 7, width: 1080 * interpolate(now, [0.2, p.d - 0.3], [0, 1], c), background: p.accent }} />
        {p.kind === "spec" && (
          <>
            {p.src && (
              <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: picH, overflow: "hidden", WebkitMaskImage: "linear-gradient(180deg, #000 58%, transparent 100%)" }}>
                <Img src={staticFile(p.src)} style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: "50% 0%", transform: `scale(${1.02 + (0.08 * now) / p.d})`, transformOrigin: "50% 40%" }} />
              </div>
            )}
            <div style={{ position: "absolute", left: 56, right: 56, top: p.src ? picH - 62 : 130, opacity: Math.min(1, pop(0.2) * 1.4), transform: `translateY(${(1 - pop(0.2)) * 40}px)` }}>
              <div style={{ ...face, fontSize: fit(p.title, 74, 968), lineHeight: 1.05, color: P.ink, whiteSpace: "nowrap" }}>{p.title}</div>
            </div>
            <div style={{ position: "absolute", left: 48, right: 48, bottom: 36, height: 236, display: "flex", gap: 20 }}>
              {p.items.map((x, i) => {
                const w = (984 - 20 * (n - 1)) / n, u = pop(x.t);
                return (
                  <div key={i} style={{ width: w, boxSizing: "border-box", padding: "24px 22px", borderRadius: 30, background: P.tile, border: `2px solid ${P.line}`, opacity: Math.min(1, u * 1.6), transform: `translateY(${(1 - u) * 70}px) scale(${0.9 + 0.1 * u})` }}>
                    <Icon n={x.icon} size={50} color={hot} />
                    <div style={{ ...face, fontSize: fit(x.value ?? "", 62, w - 48), lineHeight: 1.1, marginTop: 14, color: P.ink, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>{count(x.value ?? "", x.t)}</div>
                    <div style={{ ...sans, fontWeight: 500, fontSize: 31, lineHeight: 1.15, marginTop: 8, color: P.soft }}>{x.label}</div>
                  </div>
                );
              })}
            </div>
          </>
        )}
        {p.kind === "meter" && (
          <div style={{ position: "absolute", left: 60, right: 60, top: 120, bottom: 50, display: "flex", flexDirection: "column", justifyContent: "space-evenly" }}>
            {p.items.map((x, i) => {
              const u = pop(x.t), col = x.low ? P.soft : hot;
              return (
                <div key={i} style={{ display: "flex", alignItems: "center", gap: 30, opacity: Math.min(1, u * 1.6) * (x.low ? 0.75 : 1), transform: `translateX(${(1 - u) * -90}px)` }}>
                  <div style={{ width: 124, height: 124, borderRadius: 36, flexShrink: 0, background: x.low ? P.tile : p.accent, border: `2px solid ${P.line}`, display: "flex", alignItems: "center", justifyContent: "center" }}><Icon n={x.icon} size={66} color={x.low ? P.soft : "#0b0b0e"} /></div>
                  <div style={{ flex: 1 }}>
                    <div style={{ ...face, fontSize: fit(x.label, 58, 780), lineHeight: 1.1, color: x.low ? P.soft : P.ink, whiteSpace: "nowrap" }}>{x.label}</div>
                    <div style={{ display: "flex", gap: 9, alignItems: "center", height: 74, marginTop: 8 }}>
                      {Array.from({ length: 34 }, (_, k) => {
                        const wave = 0.5 + 0.5 * Math.sin(now * 9 + k * 0.9) * Math.sin(now * 5.3 + k * 1.7), calm = interpolate(now - x.t, [0.3, 0.9], [1, 0.1], c);
                        return <div key={k} style={{ width: 14, borderRadius: 7, height: 10 + 60 * wave * (x.low ? calm : u) * (0.55 + 0.45 * Math.sin((k / 33) * Math.PI)), background: col }} />;
                      })}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
        {p.kind === "points" && (
          <div style={{ position: "absolute", left: 60, right: 60, top: 120, bottom: 46, display: "flex", flexDirection: "column", justifyContent: "space-evenly" }}>
            {p.title && <div style={{ ...face, fontSize: fit(p.title, 60, 960), color: hot, lineHeight: 1.1, whiteSpace: "nowrap" }}>{p.title}</div>}
            {p.items.map((x, i) => {
              const u = pop(x.t);
              return (
                <div key={i} style={{ display: "flex", alignItems: "center", gap: 28, opacity: Math.min(1, u * 1.6), transform: `translateX(${(1 - u) * 90}px)` }}>
                  <div style={{ width: 88, height: 88, borderRadius: 26, flexShrink: 0, background: p.accent, display: "flex", alignItems: "center", justifyContent: "center" }}><Icon n={x.icon} size={50} color="#0b0b0e" /></div>
                  <div style={{ ...face, fontSize: fit(x.label, 54, 830), color: P.ink, whiteSpace: "nowrap" }}>{x.label}</div>
                </div>
              );
            })}
          </div>
        )}
        {p.kind === "badge" && p.items[0] && (
          <div style={{ position: "absolute", left: 64, right: 64, top: 110, bottom: 40, display: "flex", alignItems: "center", gap: 44 }}>
            <div style={{ width: 220, height: 220, borderRadius: 60, flexShrink: 0, background: `linear-gradient(150deg, #ffffff 0%, ${p.accent} 46%)`, display: "flex", alignItems: "center", justifyContent: "center", boxShadow: `0 0 70px -10px ${p.accent}`, transform: `scale(${0.4 + 0.6 * pop(0.18)}) rotate(${(1 - pop(0.18)) * -25 + Math.sin(now * 2.6) * 3}deg)` }}>
              <Icon n={p.items[0].icon} size={128} color="#0b0b0e" />
            </div>
            <div style={{ flex: 1, opacity: Math.min(1, pop(0.32) * 1.5), transform: `translateX(${(1 - pop(0.32)) * 70}px)` }}>
              <div style={{ ...face, fontSize: fit(p.title, 104, 670), lineHeight: 1.08, color: P.ink, whiteSpace: "nowrap" }}>{p.title}</div>
              {p.items[0].label && <div style={{ ...sans, fontWeight: 500, fontSize: 42, lineHeight: 1.2, marginTop: 14, color: P.soft }}>{p.items[0].label}</div>}
            </div>
          </div>
        )}
      </div>
    </AbsoluteFill>
  );
};

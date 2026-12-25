import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame } from "remotion";
import { icons } from "lucide-react";
import { Brand, BRANDS } from "./Brands";
import { useFonts } from "./Html";

export type PinData = { kind: "icon" | "pic" | "date" | "comment" | "social" | "panel"; d: number; accent: string; items?: { id: string; t: number }[]; title?: string; icon?: string; src?: string; name?: string; big?: string; small?: string };

/** A small icon, picture or calendar page beside the speaker's head (top right); the captions stay as they are. Drawn on 700 x 520. */
export const Pin: React.FC<PinData> = (p) => {
  const f = useCurrentFrame(), now = f / 30, clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
  if (!useFonts()) return null;
  const come = spring({ frame: f, fps: 30, config: { damping: 13, stiffness: 150, mass: 0.7 } });
  const go = interpolate(now, [p.d - 0.28, p.d - 0.03], [0, 1], { ...clamp, easing: Easing.in(Easing.quad) });
  const Icon = p.icon ? icons[p.icon as keyof typeof icons] : undefined;
  const move: React.CSSProperties = {
    opacity: Math.min(1, come * 1.6) * (1 - go),
    transform: `translateY(${(1 - come) * 70 + Math.sin(now * 2.1) * 6 - go * 40}px) rotate(${(1 - come) * 14 + (p.kind === "pic" ? 2.5 : -4) + Math.sin(now * 1.6) * 1.2}deg) scale(${(0.55 + 0.45 * come) * (1 - 0.15 * go)})`,
  };
  const glow = `0 0 70px -6px ${p.accent}aa, 0 34px 70px rgba(0,0,0,.6)`;
  const pop = (t: number) => spring({ frame: f - Math.round(t * 30), fps: 30, config: { damping: 11, stiffness: 190, mass: 0.6 } });
  const tile = (x: { id: string; t: number }, size: number) => {
    const u = pop(x.t), ring = interpolate(now - x.t, [0.05, 0.6], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
    return (
      <div key={x.id} style={{ textAlign: "center", opacity: Math.min(1, u * 2), transform: `translateY(${(1 - u) * 50 + Math.sin(now * 2.2 + x.t * 3) * 5}px) scale(${0.3 + 0.7 * u}) rotate(${(1 - u) * -25}deg)` }}>
        <div style={{ position: "relative" }}>
          <div style={{ position: "absolute", inset: 0, borderRadius: size * 0.27, border: `5px solid ${p.accent}`, opacity: (1 - ring) * 0.9, transform: `scale(${1 + ring * 0.55})` }} />
          <Brand id={x.id} size={size} />
        </div>
        <div style={{ marginTop: 16, fontFamily: '"Inter Tight"', fontWeight: 800, fontSize: size * 0.17, color: "#fff", textShadow: "0 3px 12px rgba(0,0,0,.8)" }}>{BRANDS[x.id]?.name}</div>
      </div>
    );
  };
  if (p.kind === "panel") // over the card of data beside the speaker, as large as the card
    return (
      <AbsoluteFill style={{ opacity: interpolate(now, [0, 0.16], [0, 1], clamp) * (1 - go) }}>
        <div style={{ position: "absolute", inset: 0, borderRadius: 34, background: "linear-gradient(160deg, #191b27, #0c0d13)", border: "1.5px solid rgba(255,255,255,.16)", boxSizing: "border-box", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 46 }}>
          <div style={{ display: "flex", gap: 32, justifyContent: "center", flexWrap: "wrap" }}>{p.items?.map((x) => tile(x, (p.items?.length ?? 1) > 2 ? 164 : 210))}</div>
          {p.title && <div style={{ fontFamily: '"Anton"', fontSize: 74, color: p.accent, lineHeight: 1, transform: `scale(${0.7 + 0.3 * pop((p.items?.at(-1)?.t ?? 0) + 0.35)})`, opacity: Math.min(1, pop((p.items?.at(-1)?.t ?? 0) + 0.35) * 1.5) }}>{p.title}</div>}
        </div>
      </AbsoluteFill>
    );
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
      <div style={move}>
        {p.kind === "pic" && p.src && (
          <div style={{ width: 540, borderRadius: 28, padding: 5, background: `linear-gradient(140deg, ${p.accent}, #fff 55%, ${p.accent})`, boxShadow: glow }}>
            <div style={{ position: "relative", borderRadius: 24, overflow: "hidden", height: 304 }}>
              <Img src={staticFile(p.src)} style={{ width: "100%", height: "100%", objectFit: "cover", transform: `scale(${1.03 + 0.07 * (now / p.d)})` }} />
              <div style={{ position: "absolute", inset: 0, background: "linear-gradient(0deg, rgba(0,0,0,.8), transparent 42%)" }} />
              <div style={{ position: "absolute", left: 24, bottom: 16, fontFamily: '"Anton"', fontSize: 50, letterSpacing: 0.5, color: "#fff" }}>{p.name}</div>
            </div>
          </div>
        )}
        {p.kind === "icon" && Icon && (
          <div style={{ width: 210, height: 210, borderRadius: 56, background: `linear-gradient(150deg, #ffffff 0%, ${p.accent} 46%)`, boxShadow: glow, display: "flex", alignItems: "center", justifyContent: "center" }}>
            <Icon size={126} strokeWidth={2.2} color="#0b0b0e" />
          </div>
        )}
        {p.kind === "social" && <div style={{ display: "flex", gap: 28 }}>{p.items?.map((x) => tile(x, (p.items?.length ?? 1) > 2 ? 150 : 190))}</div>}
        {p.kind === "comment" && ( // a comment writes itself
          <div style={{ width: 480, borderRadius: 30, padding: "28px 30px", boxSizing: "border-box", background: "#fff", boxShadow: glow, display: "flex", gap: 22, alignItems: "flex-start" }}>
            <div style={{ width: 76, height: 76, borderRadius: 99, background: p.accent, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}><icons.MessageCircle size={42} strokeWidth={2.4} color="#0b0b0e" /></div>
            <div style={{ flex: 1, paddingTop: 6 }}>
              {[0.45, 1, 0.72].map((w, i) => <div key={i} style={{ height: i ? 18 : 16, width: `${w * 100 * interpolate(now, [0.2 + i * 0.22, 0.5 + i * 0.22], [0, 1], clamp)}%`, borderRadius: 9, marginBottom: 14, background: i ? "#c9ccd6" : "#0b0b0e" }} />)}
              <div style={{ transform: `scale(${pop(0.95)})`, transformOrigin: "0 50%", display: "flex", gap: 18 }}><icons.ThumbsUp size={30} color="#0b0b0e" /><icons.Heart size={30} color="#FF0033" fill="#FF0033" /></div>
            </div>
          </div>
        )}
        {p.kind === "date" && (
          <div style={{ width: 250, borderRadius: 34, overflow: "hidden", background: "#fff", boxShadow: glow, textAlign: "center" }}>
            <div style={{ background: p.accent, height: 70, display: "flex", alignItems: "center", justifyContent: "center", fontFamily: '"Inter Tight"', fontWeight: 800, fontSize: 38, letterSpacing: 3, color: "#0b0b0e" }}>{p.small}</div>
            <div style={{ fontFamily: '"Anton"', fontSize: (p.big ?? "").length > 2 ? 100 : 132, lineHeight: (p.big ?? "").length > 2 ? 1.6 : 1.32, color: "#0b0b0e" }}>{p.big}</div>
          </div>
        )}
      </div>
    </AbsoluteFill>
  );
};

import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame } from "remotion";
import { icons } from "lucide-react";
import type { DetailData } from "./Detail";

/** Other designs of the info cards, so two videos do not show the same one (details.py picks: a reference decides, else they take turns).
    chalk: handwriting on a black board; pills: outlined pills with ticks; note: lined paper with a marker; tiles: columns; type: only big letters. */
export type Design = "chalk" | "pills" | "note" | "tiles" | "type";

const c = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const pen = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
const clip = (x: number) => Math.min(1, Math.max(0, x));
const out3 = (x: number) => 1 - Math.pow(1 - clip(x), 3);
const HAND = '"Kalam"';
const DARK = "#0b0b0e";

export const DetailDesign: React.FC<DetailData & { design: Design }> = (p) => {
  const f = useCurrentFrame(), now = f / 30, n = p.items.length;
  const e = Math.min(out3(now / 0.35), out3((p.d - now) / 0.35));
  const pop = (t: number) => spring({ frame: f - Math.round(t * 30), fps: 30, config: { damping: 15, stiffness: 170, mass: 0.7 } });
  const go = (t: number, d = 0.45) => interpolate(now - t, [0, d], [0, 1], { ...c, easing: Easing.inOut(Easing.cubic) });
  const face: React.CSSProperties = { fontFamily: `"${p.font}"`, fontWeight: p.weight, fontStyle: p.italic ? "italic" : "normal" };
  const hand: React.CSSProperties = { fontFamily: HAND, fontWeight: 700 };
  const fit = (s: string, max: number, room: number, own = `${p.italic ? "italic " : ""}${p.weight} 100px "${p.font}"`) => {
    if (!pen) return max;
    pen.font = own;
    return Math.min(max, (room * 95) / Math.max(1, pen.measureText(s).width));
  };
  const handFit = (s: string, max: number, room: number) => fit(s, max, room, `700 100px ${HAND}`);
  const count = (s: string, t: number) => {
    const m = s.match(/^(\D*)(\d+(?:\.\d+)?)(.*)$/);
    if (!m || m[2].length > 5) return s;
    return `${m[1]}${(parseFloat(m[2]) * interpolate(now - t, [0.05, 0.8], [0, 1], { ...c, easing: Easing.out(Easing.cubic) })).toFixed((m[2].split(".")[1] ?? "").length)}${m[3]}`;
  };
  const Icon: React.FC<{ n: string; size: number; color: string; w?: number }> = ({ n: name, size, color, w = 2.2 }) => { const I = icons[name as keyof typeof icons] ?? icons.Sparkles; return <I size={size} strokeWidth={w} color={color} style={{ flexShrink: 0 }} />; };
  /** A line that draws itself. */
  const Stroke: React.FC<{ d: string; w: number; h: number; t: number; color: string; size?: number; s?: React.CSSProperties; long?: number }> = ({ d, w, h, t, color, size = 7, s, long = 0.45 }) => (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{ overflow: "visible", flexShrink: 0, ...s }}><path d={d} fill="none" stroke={color} strokeWidth={size} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray="1 1" strokeDashoffset={1 - go(t, long)} opacity={now > t ? 1 : 0} /></svg>
  );
  const text = (x: { value?: string; label: string }) => (p.kind === "spec" ? "" : x.label);
  const picture = (style: React.CSSProperties) => (p.src ? <Img src={staticFile(p.src)} style={{ objectFit: "cover", ...style }} /> : null);
  const box: React.CSSProperties = { position: "absolute", left: 60, right: 60, top: 112, bottom: 44, display: "flex", flexDirection: "column", justifyContent: "space-evenly" };
  const shell = (bg: string, kids: React.ReactNode, how = `translateY(${(e - 1) * 108}%)`) => (
    <AbsoluteFill><div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: p.h, overflow: "hidden", background: bg, transform: how, boxShadow: "0 10px 40px rgba(0,0,0,.55)" }}>{kids}</div></AbsoluteFill>
  );

  if (p.design === "chalk") {
    const inks = ["#ffd84d", "#ff8a5c", "#8fe3c0"];
    const line = (w: number) => `M4 14 C ${w * 0.3} 4, ${w * 0.6} 22, ${w - 4} 9`;
    const head = p.title && (
      <div style={{ alignSelf: "center", display: "flex", flexDirection: "column", alignItems: "center" }}>
        <div style={{ ...hand, fontSize: handFit(p.title, p.kind === "badge" ? 118 : 82, 900), lineHeight: 1.1, color: "#f4f6ef", whiteSpace: "nowrap", clipPath: `inset(-20% ${100 - 102 * go(0.12, 0.5)}% -20% 0)` }}>{p.title}</div>
        <Stroke d={line(460)} w={460} h={26} t={0.45} color="#f4f6ef" size={6} />
      </div>
    );
    return shell("radial-gradient(90% 120% at 30% 20%, #1b211f, #0a0d0c 75%)", (
      <div style={{ ...box, bottom: 34 }}>
        {head}
        {p.kind === "badge" ? p.items.map((x, i) => (
          <div key={i} style={{ display: "flex", justifyContent: "center", alignItems: "center", gap: 34 }}>
            <div style={{ opacity: go(0.4), transform: `rotate(${Math.sin(now * 2.4) * 4}deg)` }}><Icon n={x.icon} size={118} color={inks[0]} w={1.6} /></div>
            {x.label && <><Stroke d="M4 40 C 40 6, 80 6, 112 34 M112 34 L 88 32 M112 34 L 108 8" w={118} h={54} t={0.7} color={inks[1]} />
              <div style={{ ...hand, fontSize: handFit(x.label, 62, 560), padding: "8px 24px 0", color: DARK, whiteSpace: "nowrap", background: `linear-gradient(90deg, ${inks[0]} ${100 * go(0.85)}%, transparent 0)`, opacity: go(0.85, 0.15) }}>{x.label}</div></>}
          </div>
        )) : p.kind === "points" ? p.items.map((x, i) => (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 26 }}>
            <Stroke d="M6 38 L 28 60 L 74 8" w={80} h={68} t={x.t} color={inks[1]} size={9} long={0.3} />
            <div style={{ ...hand, fontSize: handFit(x.label, 66, 820), lineHeight: 1.1, color: inks[i % 3 === 1 ? 2 : i % 3 === 2 ? 0 : 0], whiteSpace: "nowrap", clipPath: `inset(-20% ${100 - 103 * go(x.t + 0.1, 0.5)}% -20% 0)` }}>{x.label}</div>
          </div>
        )) : (
          <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 26, flex: 1 }}>
            {p.src && p.kind === "spec" && <div style={{ opacity: go(0.2) }}>{picture({ width: 330, height: 300, borderRadius: 26, border: "8px solid #fff", boxShadow: "0 0 34px rgba(255,255,255,.35)" })}</div>}
            {p.items.map((x, i) => (
              <React.Fragment key={i}>
                {i > 0 && p.kind === "meter" && <div style={{ ...hand, fontSize: 64, color: "#f4f6ef", opacity: go(x.t) }}>vs</div>}
                <div style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", opacity: go(x.t, 0.25) }}>
                  {p.kind === "meter" ? <Icon n={x.icon} size={100} color={x.low ? "#ff8a5c" : "#8fe3c0"} w={1.6} /> : <div style={{ ...hand, fontSize: handFit(x.value ?? "", 70, p.src ? 180 : 270), color: inks[i % 3], whiteSpace: "nowrap" }}>{count(x.value ?? "", x.t)}</div>}
                  <div style={{ ...hand, fontSize: p.kind === "meter" ? handFit(x.label, 60, 380) : 34, lineHeight: 1.15, marginTop: 10, color: "#f4f6ef", textAlign: "center" }}>{x.label}</div>
                  {p.kind === "meter" && <Stroke d={x.low ? "M60 4 L 60 84 M60 84 L 34 56 M60 84 L 86 56" : "M60 84 L 60 4 M60 4 L 34 32 M60 4 L 86 32"} w={120} h={90} t={x.t + 0.35} color={x.low ? "#ff8a5c" : "#8fe3c0"} size={10} s={{ marginTop: 14 }} />}
                </div>
              </React.Fragment>
            ))}
          </div>
        )}
      </div>
    ));
  }

  if (p.design === "pills") {
    const pill = (on: number, col: string): React.CSSProperties => ({ borderRadius: 22, border: `3px solid ${col}`, background: "rgba(9,12,28,.88)", opacity: Math.min(1, on * 1.5), transform: `scale(${0.7 + 0.3 * on})`, boxShadow: `0 8px 30px -8px ${col}` });
    return shell(`radial-gradient(80% 110% at 50% 25%, ${p.accent2}66, transparent 75%), linear-gradient(180deg, #121a3f, #090c1c)`, (
      <div style={{ ...box, alignItems: "center" }}>
        {p.title && <div style={{ ...pill(pop(0.1), p.accent), background: p.accent, padding: "14px 40px", ...face, fontSize: fit(p.title, p.kind === "badge" ? 84 : 52, 800), lineHeight: 1.15, color: DARK, whiteSpace: "nowrap" }}>{p.title}</div>}
        {p.kind === "badge" ? p.items.map((x, i) => (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 26 }}>
            <Icon n={x.icon} size={100} color={p.accent} />
            {x.label && <div style={{ ...pill(pop(0.45), p.accent), padding: "18px 34px", ...face, fontSize: fit(x.label, 50, 640), color: "#fff", whiteSpace: "nowrap" }}>{x.label} ✓</div>}
          </div>
        )) : p.kind === "points" ? p.items.map((x, i) => (
          <div key={i} style={{ ...pill(pop(x.t), i === n - 1 ? "#34d399" : p.accent), background: i === n - 1 ? "#064e3b" : "rgba(9,12,28,.88)", width: 820, boxSizing: "border-box", padding: "18px 34px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ ...face, fontSize: fit(x.label, 50, 640), lineHeight: 1.15, color: "#fff", whiteSpace: "nowrap" }}>{x.label}</span><Icon n="Check" size={52} color={i === n - 1 ? "#6ee7b7" : p.accent} w={3.4} />
          </div>
        )) : (
          <div style={{ display: "flex", gap: 26, width: "100%", alignItems: "stretch", flex: p.kind === "meter" ? "0 0 330px" : undefined }}>
            {p.src && p.kind === "spec" && picture({ width: 300, height: 300, borderRadius: 26, border: `3px solid ${p.accent}` })}
            {p.items.map((x, i) => (
              <div key={i} style={{ ...pill(pop(x.t), p.kind === "meter" ? (x.low ? "#fb7185" : "#34d399") : p.accent), flex: 1, padding: "28px 18px", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 16, minWidth: 0 }}>
                <Icon n={x.icon} size={p.kind === "meter" ? 96 : 54} color={p.kind === "meter" ? (x.low ? "#fb7185" : "#34d399") : p.accent} />
                {x.value && <div style={{ ...face, fontSize: fit(x.value, 60, p.src ? 180 : 270), color: "#fff", whiteSpace: "nowrap" }}>{count(x.value, x.t)}</div>}
                <div style={{ ...face, fontSize: p.kind === "meter" ? fit(x.label, 50, 400) : 30, color: "#fff", textAlign: "center", lineHeight: 1.15 }}>{x.label}</div>
                {p.kind === "meter" && <div style={{ width: "86%", height: 20, borderRadius: 10, background: "rgba(255,255,255,.14)" }}><div style={{ height: 20, borderRadius: 10, width: `${(x.low ? 24 : 92) * go(x.t + 0.3, 0.8)}%`, background: x.low ? "#fb7185" : "#34d399" }} /></div>}
              </div>
            ))}
          </div>
        )}
      </div>
    ));
  }

  if (p.design === "note") {
    const mark = (t: number): React.CSSProperties => ({ backgroundImage: `linear-gradient(${p.accent}aa, ${p.accent}aa)`, backgroundRepeat: "no-repeat", backgroundPosition: "0 78%", backgroundSize: `${100 * go(t + 0.25, 0.5)}% 42%` });
    return shell(`linear-gradient(135deg, ${p.accent}, ${p.accent2})`, (
      <div style={{ position: "absolute", left: 46, right: 46, top: 84, bottom: 30, borderRadius: 14, transform: `rotate(${-1.4 + 1.4 * (1 - pop(0.1))}deg) translateY(${(1 - pop(0.1)) * 200}px)`, boxShadow: "0 24px 50px -12px rgba(0,0,0,.5)", padding: "26px 50px 26px 96px", boxSizing: "border-box", display: "flex", flexDirection: "column", justifyContent: "space-evenly",
        background: "linear-gradient(90deg, transparent 70px, #e58f8f 70px, #e58f8f 73px, transparent 73px), repeating-linear-gradient(180deg, #fdfaf0 0 62px, #cfdcec 62px 64px)" }}>
        {p.title && <div style={{ ...face, fontSize: fit(p.title, p.kind === "badge" ? 96 : 66, 800), lineHeight: 1.1, color: "#15161c", whiteSpace: "nowrap" }}><span style={p.kind === "badge" ? mark(0.3) : undefined}>{p.title}</span></div>}
        {p.kind === "spec" && p.src && <div style={{ position: "absolute", right: 36, top: 24, transform: "rotate(4deg)" }}>{picture({ width: 290, height: 190, border: "12px solid #fff", boxShadow: "0 12px 26px rgba(0,0,0,.35)" })}</div>}
        {p.items.map((x, i) => (p.kind !== "badge" || x.label) && (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 26, opacity: Math.min(1, pop(x.t) * 1.6), transform: `translateX(${(1 - pop(x.t)) * 60}px)` }}>
            {p.kind === "points" ? <div style={{ ...hand, width: 76, height: 76, borderRadius: 38, border: "5px solid #15161c", fontSize: 48, lineHeight: "74px", textAlign: "center", color: "#15161c", flexShrink: 0 }}>{i + 1}</div> : <Icon n={x.icon} size={p.kind === "badge" ? 96 : 72} color="#15161c" />}
            {x.value && <span style={{ ...face, fontSize: 58, color: "#15161c", whiteSpace: "nowrap" }}>{count(x.value, x.t)}</span>}
            <span style={{ ...hand, fontSize: handFit(x.label, 60, x.value ? 430 : 690), lineHeight: 1.15, color: "#15161c", whiteSpace: "nowrap", ...(p.kind === "meter" && x.low ? { opacity: 0.6 } : mark(x.t)) }}>{x.label}</span>
            {p.kind === "meter" && <Icon n={x.low ? "TrendingDown" : "TrendingUp"} size={76} color={x.low ? "#c0392b" : "#15803d"} w={3} />}
          </div>
        ))}
      </div>
    ));
  }

  if (p.design === "tiles") {
    const light = p.paper === "light", ink = light ? "#14151b" : "#ffffff";
    return shell(light ? "#ece9e1" : "#111218", (
      <div style={{ ...box, left: 44, right: 44 }}>
        {p.title && p.kind !== "badge" && <div style={{ ...face, textAlign: "center", fontSize: fit(p.title, 62, 960), lineHeight: 1.1, color: ink, whiteSpace: "nowrap", opacity: go(0.1) }}>{p.title}</div>}
        <div style={{ display: "flex", gap: 20, flex: p.kind === "badge" ? "0 0 270px" : "0 0 340px" }}>
          {p.kind === "spec" && p.src && <div style={{ flex: 1.2, borderRadius: 34, overflow: "hidden", opacity: go(0.15) }}>{picture({ width: "100%", height: "100%" })}</div>}
          {p.items.map((x, i) => {
            const u = pop(x.t), first = i === 0 && p.kind !== "meter" || p.kind === "meter" && !x.low, ground = first ? p.accent : light ? "#ffffff" : "#23252f", on = first ? DARK : ink;
            const words = text(x) || x.label;
            return (
              <div key={i} style={{ flex: 1, minWidth: 0, borderRadius: 34, background: ground, padding: "30px 24px", boxSizing: "border-box", display: "flex", flexDirection: p.kind === "badge" ? "row" : "column", alignItems: p.kind === "badge" ? "center" : "flex-start", justifyContent: p.kind === "badge" ? "flex-start" : "space-between", gap: p.kind === "badge" ? 36 : 14, opacity: Math.min(1, u * 1.6), transform: `perspective(900px) rotateX(${(1 - u) * 60}deg) translateY(${(1 - u) * 60}px)` }}>
                <Icon n={x.icon} size={p.kind === "badge" ? 150 : 92} color={on} />
                {p.kind === "badge" ? (
                  <div style={{ minWidth: 0 }}><div style={{ ...face, fontSize: fit(p.title, 92, 690), lineHeight: 1.08, color: on, whiteSpace: "nowrap" }}>{p.title}</div>{x.label && <div style={{ fontFamily: '"Inter Tight"', fontWeight: 700, fontSize: 42, marginTop: 10, color: on }}>{x.label}</div>}</div>
                ) : (
                  <div style={{ width: "100%" }}>
                    {x.value && <div style={{ ...face, fontSize: fit(x.value, 60, p.src ? 170 : 250), color: on, whiteSpace: "nowrap" }}>{count(x.value, x.t)}</div>}
                    <div style={{ ...face, fontSize: Math.min(x.value ? 30 : 48, ...words.split(" ").map((q) => fit(q, 48, (992 - 20 * (n - 1)) / n - 52))), lineHeight: 1.12, color: on }}>{x.label}</div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    ));
  }

  // type: letters only, on the colour of the video
  const wipe = (t: number): React.CSSProperties => ({ transform: `translateY(${(1 - pop(t)) * 110}%)` });
  return shell(p.accent, (
    <div style={{ ...box, top: 104, bottom: 30, color: DARK }}>
      {p.title && <div style={{ overflow: "hidden" }}><div style={{ ...face, fontSize: fit(p.title.toUpperCase(), p.kind === "badge" ? 170 : 58, 960), lineHeight: 1.08, whiteSpace: "nowrap", ...wipe(0.12) }}>{p.title.toUpperCase()}</div></div>}
      {p.items.map((x, i) => (p.kind !== "badge" || x.label) && (
        <div key={i} style={{ overflow: "hidden", borderTop: `5px solid ${DARK}`, paddingTop: 10 }}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 30, ...wipe(x.t) }}>
            {p.kind === "points" && <span style={{ fontFamily: '"Inter Tight"', fontWeight: 700, fontSize: 40 }}>{`0${i + 1}`}</span>}
            {x.value && <span style={{ ...face, fontSize: 84, lineHeight: 1.1, whiteSpace: "nowrap" }}>{count(x.value, x.t)}</span>}
            <span style={{ ...face, fontSize: fit(x.label, x.value ? 46 : p.kind === "meter" && x.low ? 60 : 92, x.value ? 560 : p.kind === "meter" ? 800 : 860), lineHeight: 1.1, whiteSpace: "nowrap", opacity: p.kind === "meter" && x.low ? 0.55 : 1 }}>{x.label}</span>
            {p.kind === "meter" && <span style={{ marginLeft: "auto", alignSelf: "center" }}><Icon n={x.low ? "ArrowDown" : "ArrowUp"} size={x.low ? 70 : 120} color={DARK} w={3.4} /></span>}
          </div>
        </div>
      ))}
    </div>
  ));
};

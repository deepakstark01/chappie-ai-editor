// UI cards layer: info card, list card, comment bar, tilted sticker, fact tag, ? / ! bursts and a
// YouTube-style subscribe end card. Pure HTML/CSS: Chrome draws the gradients, glows and rounded shapes
// (on the GPU with --gl=angle).
//
// Motion + style come from anim.tsx (Framer-Motion-style): every card gets its own entrance / exit /
// letter effect / colour palette, an animated gradient border and a landing burst, so no two cards in a
// short look or move alike. On a talking head each card is placed in the free space around the face.
import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { Card, Mark } from "./types";
import { AnimText, CountUp, Frame, IconChip, Look, Motion, pickLooks, useCard, useDelayedSpring } from "./anim";

const UI = '"Inter", "Segoe UI", sans-serif';
const BOLD = '"Montserrat", "Segoe UI", sans-serif';
const EMOJI = '"Segoe UI Emoji", "Apple Color Emoji", sans-serif';
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** 0→1 entrance spring, 1→0 exit over the last 0.25 s; null when off screen (marks, end card). */
const useLife = (t: number, d: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = frame - Math.round(t * fps);
  const total = Math.round(d * fps);
  if (f < 0 || f > total) return null;
  const inn = spring({ frame: f, fps, config: { damping: 14, stiffness: 190, mass: 0.7 } });
  const out = interpolate(f, [total - 0.25 * fps, total], [1, 0], clamp);
  return { f, fps, inn, out, k: Math.min(inn, out) };
};

export type Layout = { width: number; height: number; gameTop: number; gameHeight: number; captionY: number };
const full = (L: Layout) => L.gameHeight > L.height * 0.9; // talking head / vertical source: one frame

// ---------------------------------------------------------------------------------------------------
// Placement. Gaming: the gameplay band below the facecam. Talking head: the free zone around the head
// (above it, between chin and captions, or below the captions), scaled down if the zone is short.
// ---------------------------------------------------------------------------------------------------
type Zone = "top" | "mid" | "bottom";
type Spot = { top: number; scale: number; zone: Zone };

const DEFAULT_ICON: Record<Card["kind"], string> = { info: "📌", list: "🤔", comment: "💬", sticker: "🔥", tag: "⚡" };
const PREFER: Record<Card["kind"], Zone[]> = {
  info: ["bottom", "mid", "top"], list: ["bottom", "mid", "top"], comment: ["bottom", "mid", "top"],
  sticker: ["top", "mid", "bottom"], tag: ["mid", "bottom", "top"],
};
/** Card height at scale 1 (px). */
const need = (c: Card) =>
  c.kind === "info" ? (c.sub ? 196 : 160) :
  c.kind === "list" ? 168 + 96 * Math.min(4, (c.items || []).length) :
  c.kind === "sticker" ? 150 : c.kind === "tag" ? 124 : 132;

const place = (c: Card, L: Layout): Spot | null => {
  if (!full(L)) return null;
  const capTop = L.captionY - 175; // karaoke captions band
  const capBot = L.captionY + 75;
  const safeBottom = L.height - 250; // Shorts / Reels title + buttons
  const [, fy, , fh] = c.face || [0, 0, 0, 0];
  const zones: Record<Zone, [number, number]> = c.face
    ? { top: [150, fy - 24], mid: [fy + fh + 24, capTop - 12], bottom: [capBot + 12, safeBottom] }
    : { top: [150, 150], mid: [0, 0], bottom: [capBot + 12, safeBottom] };
  const h = need(c);
  for (const z of PREFER[c.kind]) {
    const [a, b] = zones[z];
    if (b - a >= h) return { top: a + (b - a - h) / 2, scale: 1, zone: z };
  }
  let best: Zone = "bottom";
  for (const z of ["top", "mid", "bottom"] as Zone[]) {
    if (zones[z][1] - zones[z][0] > zones[best][1] - zones[best][0]) best = z;
  }
  const [a, b] = zones[best];
  return { top: a, scale: Math.max(0.62, Math.min(1, (b - a) / h)), zone: best };
};

/** Positions a card: talking head = centred in its free zone; gaming = the given fallback style. */
const Slot: React.FC<{ c: Card; L: Layout; fallback: React.CSSProperties; align?: "center" | "left" | "right";
  tilt?: number; children: React.ReactNode }> = ({ c, L, fallback, align = "center", tilt = 0, children }) => {
  const s = place(c, L);
  if (!s) return <div style={{ position: "absolute", ...fallback, transform: tilt ? `rotate(${tilt}deg)` : undefined }}>{children}</div>;
  const justify = c.kind === "sticker" && s.zone === "top" ? "flex-end" : align === "left" ? "flex-start" : align === "right" ? "flex-end" : "center";
  return (
    <div style={{ position: "absolute", left: 56, right: 56, top: s.top, display: "flex", justifyContent: justify }}>
      <div style={{ transform: `scale(${s.scale})${tilt ? ` rotate(${tilt}deg)` : ""}`, transformOrigin: "top center" }}>{children}</div>
    </div>
  );
};

// ---------------------------------------------------------------------------------------------------
// Cards
// ---------------------------------------------------------------------------------------------------
const InfoBody: React.FC<{ c: Card }> = ({ c }) => {
  const { look } = useCard();
  const pal = look.pal;
  return (
    <Frame pad="24px 40px 24px 24px">
      <div style={{ display: "flex", alignItems: "center", gap: 26, maxWidth: 860 }}>
        <IconChip icon={c.icon || DEFAULT_ICON.info} />
        <div>
          <div style={{ fontFamily: BOLD, fontWeight: 800, fontSize: 64, color: pal.text, letterSpacing: 0.5, lineHeight: 1.02,
            textShadow: pal.dark ? "0 3px 12px rgba(0,0,0,0.35)" : "none" }}>
            <AnimText text={c.title || ""} delay={0.1} />
          </div>
          {c.sub ? <div style={{ fontFamily: UI, fontWeight: 600, fontSize: 36, color: pal.sub, marginTop: 8 }}>
            <AnimText text={c.sub} delay={0.36} fx="blur" stagger={0.016} />
          </div> : null}
        </div>
      </div>
    </Frame>
  );
};

const InfoCard: React.FC<{ c: Card; L: Layout; look: Look }> = ({ c, L, look }) => (
  <Slot c={c} L={L} align="left" fallback={{ left: 44, top: L.gameTop + 120 }}>
    <Motion t={c.t} d={c.d} look={look} radius={34}><InfoBody c={c} /></Motion>
  </Slot>
);

const ListItem: React.FC<{ text: string; i: number }> = ({ text, i }) => {
  const { look } = useCard();
  const pal = look.pal;
  const delay = 0.32 + i * 0.26;
  const s = useDelayedSpring(delay, "snappy");
  const n = useDelayedSpring(delay + 0.04, "bouncy");
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 20, marginTop: 14, padding: "12px 18px", borderRadius: 20,
      background: pal.row, opacity: Math.min(1, Math.max(0, s * 1.5)), transform: `translateX(${(1 - s) * 70}px)` }}>
      <div style={{ width: 56, height: 56, borderRadius: 56, flex: "none", display: "flex", alignItems: "center",
        justifyContent: "center", background: `linear-gradient(135deg, ${pal.edgeA}, ${pal.edgeB})`, color: pal.dark ? "#0B0D10" : "#fff",
        fontFamily: BOLD, fontWeight: 800, fontSize: 30, boxShadow: `0 6px 18px ${pal.glow}`,
        transform: `scale(${Math.max(0, n)}) rotate(${(1 - n) * -140}deg)` }}>{i + 1}</div>
      <div style={{ fontFamily: UI, fontWeight: 700, fontSize: 42, color: pal.text }}>
        <AnimText text={text} delay={delay + 0.05} stagger={0.018} />
      </div>
    </div>
  );
};

const ListBody: React.FC<{ c: Card }> = ({ c }) => {
  const { look } = useCard();
  const pal = look.pal;
  return (
    <Frame pad="26px 28px 30px">
      <div style={{ width: 600 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
          <IconChip icon={c.icon || DEFAULT_ICON.list} size={72} />
          <div style={{ fontFamily: BOLD, fontWeight: 800, fontSize: 46, color: pal.dark ? pal.accent : pal.accent, lineHeight: 1.05 }}>
            <AnimText text={c.title || ""} delay={0.1} />
          </div>
        </div>
        {(c.items || []).slice(0, 4).map((it, i) => <ListItem key={i} text={it} i={i} />)}
      </div>
    </Frame>
  );
};

const ListCard: React.FC<{ c: Card; L: Layout; look: Look }> = ({ c, L, look }) => (
  <Slot c={c} L={L} align="right" fallback={{ right: 44, top: L.gameTop + 120 }}>
    <Motion t={c.t} d={c.d} look={look} radius={34}><ListBody c={c} /></Motion>
  </Slot>
);

const CommentInner: React.FC<{ c: Card }> = ({ c }) => {
  const { f, fps, look } = useCard();
  const pal = look.pal;
  const word = (c.text || "").toUpperCase();
  const typed = word.slice(0, Math.max(0, Math.floor((f / fps - 0.35) * 14)));
  const postAt = 0.35 + word.length / 14 + 0.25;
  const posted = f / fps > postAt;
  const pulse = posted ? 1 + 0.08 * Math.sin((f / fps - postAt) * 16) * Math.exp(-(f / fps - postAt) * 3) : 1;
  return (
    <Frame radius={999} pad="16px 18px 16px 18px" burst={false}>
      <div style={{ display: "flex", alignItems: "center", gap: 20, minWidth: 700 }}>
        <IconChip icon={c.icon || DEFAULT_ICON.comment} size={70} delay={0.06} />
        <span style={{ fontFamily: UI, fontWeight: 600, fontSize: 36, color: pal.sub }}>Comment</span>
        <span style={{ fontFamily: BOLD, fontWeight: 800, fontSize: 46, color: pal.text, flex: 1 }}>
          {typed}<span style={{ opacity: posted ? 0 : Math.floor(f / 8) % 2, color: pal.accent }}>|</span>
        </span>
        <div style={{ padding: "14px 30px", borderRadius: 999,
          background: posted ? "linear-gradient(135deg,#22C55E,#16A34A)" : `linear-gradient(135deg, ${pal.edgeA}, ${pal.edgeB})`,
          color: posted ? "#fff" : pal.dark ? "#0B0D10" : "#fff", fontFamily: BOLD, fontWeight: 800, fontSize: 32,
          transform: `scale(${pulse})`, boxShadow: posted ? "0 0 0 8px rgba(34,197,94,0.25)" : `0 8px 22px ${pal.glow}` }}>
          {posted ? "POSTED ✓" : "POST"}
        </div>
      </div>
    </Frame>
  );
};

const CommentBar: React.FC<{ c: Card; L: Layout; look: Look }> = ({ c, L, look }) => (
  <Slot c={c} L={L} fallback={{ left: 60, right: 60, top: L.captionY + 110, display: "flex", justifyContent: "center" }}>
    <Motion t={c.t} d={c.d} look={look} radius={999}><CommentInner c={c} /></Motion>
  </Slot>
);

const StickerInner: React.FC<{ c: Card }> = ({ c }) => {
  const { p, look } = useCard();
  const pal = look.pal;
  const sh = Math.min(1, Math.max(0, p));
  return (
    <div style={{ position: "relative", display: "flex", alignItems: "center", gap: 14, padding: "16px 34px 16px 22px",
      borderRadius: 18, background: `linear-gradient(135deg, ${pal.edgeA}, ${pal.edgeB})`, color: "#0B0D10",
      fontFamily: BOLD, fontWeight: 800, fontSize: 70, letterSpacing: 1, border: "6px solid #0B0D10",
      boxShadow: `${9 * sh}px ${11 * sh}px 0 #0B0D10, 0 20px 60px ${pal.glow}` }}>
      <span style={{ fontFamily: EMOJI, fontSize: 64, transform: `rotate(${-12 + 10 * Math.sin(p * 3)}deg)` }}>{c.icon || DEFAULT_ICON.sticker}</span>
      <AnimText text={c.text || ""} delay={0.08} fx="pop" stagger={0.03} />
    </div>
  );
};

const Sticker: React.FC<{ c: Card; L: Layout; look: Look }> = ({ c, L, look }) => (
  <Slot c={c} L={L} tilt={-7} fallback={{ right: 50, top: L.gameTop - 70 }}>
    <Motion t={c.t} d={c.d} look={look} radius={18}><StickerInner c={c} /></Motion>
  </Slot>
);

/** Pulsing live dot. */
const TagDot: React.FC<{ color: string }> = ({ color }) => {
  const { f, fps } = useCard();
  const ring = ((f / fps) * 1.6) % 1;
  return (
    <div style={{ position: "relative", width: 24, height: 24, flex: "none" }}>
      <div style={{ position: "absolute", inset: 0, borderRadius: 24, background: color }} />
      <div style={{ position: "absolute", inset: 0, borderRadius: 24, border: `3px solid ${color}`,
        transform: `scale(${1 + ring * 1.6})`, opacity: 1 - ring }} />
    </div>
  );
};

const TagBody: React.FC<{ c: Card }> = ({ c }) => {
  const { look } = useCard();
  const pal = look.pal;
  return (
    <Frame radius={999} pad="14px 40px 14px 18px">
      <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
        <IconChip icon={c.icon || DEFAULT_ICON.tag} size={70} delay={0.08} />
        <TagDot color={pal.edgeA} />
        <span style={{ fontFamily: BOLD, fontWeight: 800, fontSize: 58, color: pal.text, letterSpacing: 1 }}>
          <CountUp text={c.text || ""} />
        </span>
      </div>
    </Frame>
  );
};

const Tag: React.FC<{ c: Card; L: Layout; look: Look }> = ({ c, L, look }) => (
  <Slot c={c} L={L} fallback={{ left: 0, right: 0, top: L.captionY + 110, display: "flex", justifyContent: "center" }}>
    <Motion t={c.t} d={c.d} look={look} radius={999}><TagBody c={c} /></Motion>
  </Slot>
);

/** Three big ? or ! spring in beside the action, wobble and float up. */
const MarkBurst: React.FC<{ m: Mark; L: Layout; seed: number }> = ({ m, L, seed }) => {
  const life = useLife(m.t, 1.3);
  if (!life) return null;
  const { f, fps, out } = life;
  const colors = m.mark === "!" ? ["#FF3B3B", "#FFE500", "#FFFFFF"] : ["#FFE500", "#FFFFFF", "#3BD8FF"];
  const side = seed % 2 ? -1 : 1;
  const slots = [[0.17, 0.42, 250, -14, 0], [0.83, 0.30, 190, 12, 0.09], [0.74, 0.62, 140, 20, 0.17]];
  return (
    <>
      {slots.map(([fx, fy, size, tilt, delay], i) => {
        const g = f - Math.round(delay * fps);
        if (g < 0) return null;
        const pop = spring({ frame: g, fps, config: { damping: 8, stiffness: 260, mass: 0.6 } });
        const wob = Math.sin((g / fps) * 11 + i) * 10 * interpolate(g, [0, 0.7 * fps], [1, 0.25], clamp);
        const x = L.width * (side > 0 ? fx : 1 - fx);
        const y = L.gameTop + L.gameHeight * fy - 50 * (g / fps / 1.3);
        return (
          <div key={i} style={{ position: "absolute", left: x, top: y, opacity: out,
            transform: `translate(-50%,-50%) scale(${pop}) rotate(${tilt * side + wob}deg)`,
            fontFamily: "Anton", fontSize: size, color: colors[i], lineHeight: 1,
            WebkitTextStroke: `${size * 0.05}px #000`, textShadow: `0 ${size * 0.06}px 0 #000` }}>{m.mark}</div>
        );
      })}
    </>
  );
};

/** YouTube-style subscribe button that gets clicked: red SUBSCRIBE → grey Subscribed + bell. */
export const SubscribeEnd: React.FC<{ L: Layout; seconds: number; duration: number }> = ({ L, seconds, duration }) => {
  const life = useLife(duration - seconds, seconds);
  if (!life) return null;
  const { f, fps, inn } = life;
  const clickAt = 0.8 * fps;
  const done = f > clickAt;
  const press = f > clickAt - 4 && f < clickAt + 4 ? 0.92 : 1;
  const cursor = interpolate(f, [0.2 * fps, clickAt], [1, 0], clamp);
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: L.height - 420 + (1 - inn) * 300,
      display: "flex", justifyContent: "center" }}>
      <div style={{ position: "relative", display: "flex", alignItems: "center", gap: 18, padding: "24px 48px",
        borderRadius: 999, background: done ? "#2A2D33" : "#FF0033", color: "#fff", fontFamily: BOLD,
        fontWeight: 800, fontSize: 56, transform: `scale(${press})`, boxShadow: "0 20px 50px rgba(0,0,0,0.5)" }}>
        {done ? <span style={{ fontFamily: EMOJI, fontSize: 50 }}>🔔</span> : null}
        {done ? "SUBSCRIBED" : "SUBSCRIBE"}
        <div style={{ position: "absolute", right: -30 + cursor * 120, bottom: -46 - cursor * 90,
          fontFamily: EMOJI, fontSize: 70, opacity: f < clickAt + 0.5 * fps ? 1 : 0 }}>👆</div>
      </div>
    </div>
  );
};

export const CardsLayer: React.FC<{ cards: Card[]; marks: Mark[]; L: Layout }> = ({ cards, marks, L }) => {
  const looks = pickLooks(cards);
  return (
    <>
      {cards.map((c, i) =>
        c.kind === "info" ? <InfoCard key={`ca${i}`} c={c} L={L} look={looks[i]} /> :
        c.kind === "list" ? <ListCard key={`ca${i}`} c={c} L={L} look={looks[i]} /> :
        c.kind === "comment" ? <CommentBar key={`ca${i}`} c={c} L={L} look={looks[i]} /> :
        c.kind === "sticker" ? <Sticker key={`ca${i}`} c={c} L={L} look={looks[i]} /> :
        c.kind === "tag" ? <Tag key={`ca${i}`} c={c} L={L} look={looks[i]} /> : null)}
      {marks.map((m, i) => <MarkBurst key={`m${i}`} m={m} L={L} seed={i} />)}
    </>
  );
};

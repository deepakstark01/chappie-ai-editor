// Venom-style UI layer: clean dark cards, lime accents, numbered badges, a comment bar, a tilted
// sticker, a spec tag, ? / ! bursts and a YouTube-style subscribe end card. Pure HTML/CSS: Chrome
// draws the shadows, gradients and rounded shapes (on the GPU with --gl=angle).
import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { Card, Mark } from "./types";

const LIME = "#C6FF3D";
const GREEN = "#2BD96B";
const INK = "rgba(13,15,19,0.90)";
const UI = '"Inter", "Segoe UI", sans-serif';
const BOLD = '"Montserrat", "Segoe UI", sans-serif';
const EMOJI = '"Segoe UI Emoji", "Apple Color Emoji", sans-serif';
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** 0→1 entrance spring, 1→0 exit over the last 0.25 s; null when off screen. */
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
const cardTop = (L: Layout) => (full(L) ? L.captionY - 430 : L.gameTop + 120); // below the game's health bar

const Badge: React.FC<{ n: number; size?: number }> = ({ n, size = 62 }) => (
  <div style={{ width: size, height: size, borderRadius: size, background: GREEN, color: "#06130A",
    display: "flex", alignItems: "center", justifyContent: "center", fontFamily: BOLD, fontWeight: 800,
    fontSize: size * 0.52, boxShadow: `0 0 0 6px rgba(43,217,107,0.22)`, flex: "none" }}>{n}</div>
);

const InfoCard: React.FC<{ c: Card; L: Layout }> = ({ c, L }) => {
  const life = useLife(c.t, c.d);
  if (!life) return null;
  const { k, inn } = life;
  return (
    <div style={{ position: "absolute", left: 44, top: cardTop(L), opacity: k,
      transform: `translateX(${(1 - inn) * -120}px) scale(${0.92 + 0.08 * inn})`, transformOrigin: "left center" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 22, padding: "22px 34px 22px 22px", borderRadius: 30,
        background: INK, border: "2px solid rgba(255,255,255,0.10)", boxShadow: "0 24px 60px rgba(0,0,0,0.55)" }}>
        {c.n ? <Badge n={c.n} /> : <div style={{ width: 14, height: 62, borderRadius: 7, background: LIME }} />}
        <div>
          <div style={{ fontFamily: BOLD, fontWeight: 800, fontSize: 50, color: "#fff", letterSpacing: 0.5,
            lineHeight: 1.05 }}>{c.title}</div>
          {c.sub ? <div style={{ fontFamily: UI, fontWeight: 600, fontSize: 30, color: "rgba(255,255,255,0.62)",
            marginTop: 6 }}>{c.sub}</div> : null}
        </div>
      </div>
    </div>
  );
};

const ListCard: React.FC<{ c: Card; L: Layout }> = ({ c, L }) => {
  const life = useLife(c.t, c.d);
  if (!life) return null;
  const { k, inn, f, fps } = life;
  const items = (c.items || []).slice(0, 4);
  return (
    <div style={{ position: "absolute", right: 44, top: cardTop(L), opacity: k, width: 560,
      transform: `translateX(${(1 - inn) * 140}px)` }}>
      <div style={{ padding: "26px 30px", borderRadius: 30, background: INK, border: "2px solid rgba(255,255,255,0.10)",
        boxShadow: "0 24px 60px rgba(0,0,0,0.55)" }}>
        <div style={{ fontFamily: BOLD, fontWeight: 800, fontSize: 40, color: LIME, marginBottom: 14 }}>{c.title}</div>
        {items.map((it, i) => {
          const s = spring({ frame: f - Math.round((0.35 + i * 0.32) * fps), fps, config: { damping: 13, stiffness: 220 } });
          return (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 18, margin: "12px 0", opacity: s,
              transform: `translateY(${(1 - s) * 24}px)` }}>
              <Badge n={i + 1} size={46} />
              <div style={{ fontFamily: UI, fontWeight: 700, fontSize: 36, color: "#fff" }}>{it}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

const CommentBar: React.FC<{ c: Card; L: Layout }> = ({ c, L }) => {
  const life = useLife(c.t, c.d);
  if (!life) return null;
  const { k, inn, f, fps } = life;
  const word = (c.text || "").toUpperCase();
  const typed = word.slice(0, Math.max(0, Math.floor((f / fps - 0.3) * 14)));
  const posted = f / fps > 0.3 + word.length / 14 + 0.25;
  const pulse = posted ? 1 + 0.06 * Math.sin(f / fps * 14) * Math.exp(-(f / fps - 0.9)) : 1;
  return (
    <div style={{ position: "absolute", left: 60, right: 60, top: full(L) ? Math.min(L.captionY + 150, L.height - 470) : L.captionY + 110,
      opacity: k, transform: `translateY(${(1 - inn) * 80}px)`, display: "flex", justifyContent: "center" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 20, padding: "18px 20px 18px 30px", borderRadius: 999,
        background: "#fff", boxShadow: "0 20px 50px rgba(0,0,0,0.45)", minWidth: 640 }}>
        <span style={{ fontFamily: EMOJI, fontSize: 44 }}>💬</span>
        <span style={{ fontFamily: UI, fontWeight: 600, fontSize: 36, color: "#8A8F98" }}>Comment</span>
        <span style={{ fontFamily: BOLD, fontWeight: 800, fontSize: 42, color: "#0B0D10", flex: 1 }}>
          {typed}<span style={{ opacity: posted ? 0 : (Math.floor(f / 8) % 2) }}>|</span>
        </span>
        <div style={{ padding: "12px 26px", borderRadius: 999, background: posted ? GREEN : "#2F6BFF",
          color: "#fff", fontFamily: BOLD, fontWeight: 800, fontSize: 30, transform: `scale(${pulse})` }}>
          {posted ? "POSTED ✓" : "POST"}
        </div>
      </div>
    </div>
  );
};

const Sticker: React.FC<{ c: Card; L: Layout }> = ({ c, L }) => {
  const life = useLife(c.t, c.d);
  if (!life) return null;
  const { inn, out, fps, f } = life;
  const slam = spring({ frame: f, fps, config: { damping: 8, stiffness: 260, mass: 0.5 } });
  const top = full(L) ? L.height * 0.16 : L.gameTop - 70;
  return (
    <div style={{ position: "absolute", right: 50, top, opacity: out,
      transform: `rotate(-9deg) scale(${interpolate(slam, [0, 1], [2.2, 1])})`, transformOrigin: "center" }}>
      <div style={{ padding: "16px 30px", borderRadius: 16, background: LIME, color: "#0B0D10", fontFamily: BOLD,
        fontWeight: 800, fontSize: 66, letterSpacing: 1, border: "6px solid #0B0D10",
        boxShadow: `${8 * inn}px ${10 * inn}px 0 #0B0D10` }}>{c.text}</div>
    </div>
  );
};

const Tag: React.FC<{ c: Card; L: Layout }> = ({ c, L }) => {
  const life = useLife(c.t, c.d);
  if (!life) return null;
  const { k, inn } = life;
  const top = full(L) ? L.captionY - 190 : L.captionY + 110; // below the captions, above the game HUD
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top, display: "flex", justifyContent: "center", opacity: k }}>
      <div style={{ display: "flex", alignItems: "center", gap: 16, padding: "14px 34px", borderRadius: 999,
        background: "linear-gradient(180deg,#FFB020,#FF7A00)", color: "#1A0E00", fontFamily: BOLD, fontWeight: 800,
        fontSize: 54, boxShadow: "0 16px 40px rgba(0,0,0,0.5)", transform: `scale(${0.6 + 0.4 * inn}) rotate(${(1 - inn) * -6}deg)` }}>
        <div style={{ width: 22, height: 22, borderRadius: 22, background: "#1A0E00" }} />
        {c.text}
      </div>
    </div>
  );
};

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
        const wob = Math.sin(g / fps * 11 + i) * 10 * interpolate(g, [0, 0.7 * fps], [1, 0.25], clamp);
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

export const CardsLayer: React.FC<{ cards: Card[]; marks: Mark[]; L: Layout }> = ({ cards, marks, L }) => (
  <>
    {cards.map((c, i) =>
      c.kind === "info" ? <InfoCard key={`ca${i}`} c={c} L={L} /> :
      c.kind === "list" ? <ListCard key={`ca${i}`} c={c} L={L} /> :
      c.kind === "comment" ? <CommentBar key={`ca${i}`} c={c} L={L} /> :
      c.kind === "sticker" ? <Sticker key={`ca${i}`} c={c} L={L} /> :
      c.kind === "tag" ? <Tag key={`ca${i}`} c={c} L={L} /> : null)}
    {marks.map((m, i) => <MarkBurst key={`m${i}`} m={m} L={L} seed={i} />)}
  </>
);

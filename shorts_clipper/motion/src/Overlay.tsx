import React, { useEffect, useState } from "react";
import {
  AbsoluteFill,
  continueRender,
  delayRender,
  interpolate,
  random,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import timing from "./timing.json";
import { EmojiBurst, Keyword, OverlayProps } from "./types";
import { CardsLayer, SubscribeEnd } from "./Cards";
import { FunLayer } from "./Fun";

const EMOJI_FONT = '"Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", sans-serif';
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** Load the engine's own fonts (assets/fonts) before the first frame is captured. */
const useFonts = () => {
  const [handle] = useState(() => delayRender("fonts"));
  useEffect(() => {
    const faces = [
      new FontFace("Anton", `url(${staticFile("fonts/Anton-Regular.ttf")})`),
      new FontFace("Montserrat", `url(${staticFile("fonts/Montserrat-ExtraBold.ttf")})`, { weight: "800" }),
      new FontFace("Inter", `url(${staticFile("fonts/Inter.ttf")})`, { weight: "100 900" }),
    ];
    Promise.all(faces.map((f) => f.load()))
      .then((loaded) => loaded.forEach((f) => document.fonts.add(f)))
      .finally(() => continueRender(handle));
  }, [handle]);
};

/** Frames since `t` seconds (negative before it). */
const useSince = (t: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return frame - Math.round(t * fps);
};

// ---------------------------------------------------------------------------
// Keyword pop: big outlined word that springs in with a tilt, holds, then snaps out.
// ---------------------------------------------------------------------------
const KEYWORD_HOLD = timing.keywordHold; // seconds on screen

const KeywordPop: React.FC<{ k: Keyword; y: number; index: number }> = ({ k, y, index }) => {
  const { fps, width } = useVideoConfig();
  const f = useSince(k.t);
  const total = Math.round(KEYWORD_HOLD * fps);
  if (f < 0 || f > total) return null;

  const pop = spring({ frame: f, fps, config: { damping: 9, stiffness: 210, mass: 0.6 } });
  const out = interpolate(f, [total - 0.14 * fps, total], [1, 0], clamp);
  const scale = pop * interpolate(out, [0, 1], [0.6, 1]);
  const tilt = (index % 2 ? 4 : -4) * (1 - pop * 0.5);
  const wobble = Math.sin(f / fps * 9) * 1.2 * interpolate(f, [0, 0.6 * fps], [1, 0], clamp);
  const size = Math.min(160, Math.floor((width * 0.86) / Math.max(4, k.text.length * 0.55)));
  const glow = interpolate(f, [0, 0.25 * fps], [1, 0], clamp);

  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: y, display: "flex", justifyContent: "center" }}>
      {/* soft burst behind the word as it lands */}
      <div
        style={{
          position: "absolute",
          top: -size * 0.6,
          width: size * 4.5,
          height: size * 2.2,
          borderRadius: "50%",
          background: "radial-gradient(closest-side, rgba(255,255,255,0.85), rgba(255,229,0,0.35) 55%, rgba(255,229,0,0))",
          opacity: glow * out,
          transform: `scale(${0.5 + pop})`,
        }}
      />
      <div
        style={{
          fontFamily: "Anton",
          fontSize: size,
          lineHeight: 1,
          letterSpacing: 2,
          color: k.color || "#FFE500",
          WebkitTextStroke: `${Math.round(size * 0.11)}px #000`,
          paintOrder: "stroke fill",
          textShadow: "0 10px 0 #000, 0 14px 30px rgba(0,0,0,0.55)",
          transform: `scale(${scale}) rotate(${tilt + wobble}deg)`,
          opacity: out,
          whiteSpace: "nowrap",
        }}
      >
        {k.text}
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// Emoji burst: one big emoji pops at the caption line, a few small ones float up.
// ---------------------------------------------------------------------------
const BURST_LEN = timing.emojiBurst;

/** side = 0: centred over the captions (gaming); -1 / 1: up the left / right edge (talking head,
 *  so the burst never covers the face). */
const EmojiPop: React.FC<{ e: EmojiBurst; y: number; seed: number; side?: number }> = ({ e, y, seed, side = 0 }) => {
  const { fps, width } = useVideoConfig();
  const cx = side === 0 ? width / 2 : side < 0 ? width * 0.13 : width * 0.87;
  const spread = side === 0 ? 0.75 : 0.16;
  const f = useSince(e.t);
  const total = Math.round(BURST_LEN * fps);
  if (f < 0 || f > total) return null;
  const fade = interpolate(f, [total - 0.35 * fps, total], [1, 0], clamp);

  const big = spring({ frame: f, fps, config: { damping: 7, stiffness: 240, mass: 0.5 } });
  const bigRot = Math.sin(f / fps * 14) * 12 * interpolate(f, [0, 0.8 * fps], [1, 0.15], clamp);
  const small = Array.from({ length: 6 }, (_, i) => {
    const r = (n: number) => random(`${seed}-${i}-${n}`);
    const delay = Math.round(r(0) * 0.25 * fps);
    const g = f - delay;
    if (g < 0) return null;
    const p = interpolate(g, [0, total - delay], [0, 1], clamp);
    const dx = (r(1) - 0.5) * width * spread;
    const rise = 260 + r(2) * 380;
    const s = spring({ frame: g, fps, config: { damping: 12, stiffness: 200 } }) * (0.55 + r(3) * 0.5);
    return (
      <div
        key={i}
        style={{
          position: "absolute",
          left: cx + dx * Math.sqrt(p) - 45,
          top: y - 60 - rise * (1 - (1 - p) * (1 - p)),
          fontSize: 90,
          fontFamily: EMOJI_FONT,
          transform: `scale(${s}) rotate(${(r(4) - 0.5) * 70 * p}deg)`,
          opacity: fade,
        }}
      >
        {e.emoji}
      </div>
    );
  });

  return (
    <>
      {small}
      <div
        style={{
          position: "absolute",
          left: cx - 120,
          width: 240,
          top: y - 250,
          textAlign: "center",
          fontSize: side === 0 ? 170 : 140,
          fontFamily: EMOJI_FONT,
          transform: `scale(${big}) rotate(${bigRot}deg)`,
          opacity: fade,
          filter: "drop-shadow(0 10px 14px rgba(0,0,0,0.5))",
        }}
      >
        {e.emoji}
      </div>
    </>
  );
};

// ---------------------------------------------------------------------------
// Cut streak: a fast diagonal light sweep over the gameplay that hides a jump cut.
// ---------------------------------------------------------------------------
const CutStreak: React.FC<{ t: number; top: number; height: number }> = ({ t, top, height }) => {
  const { fps, width } = useVideoConfig();
  const f = useSince(t) + Math.round(timing.cutLead * fps); // starts just before the cut
  const total = Math.round(timing.cutLen * fps);
  if (f < 0 || f > total) return null;
  const x = interpolate(f, [0, total], [-width * 0.9, width * 1.1]);
  return (
    <div style={{ position: "absolute", left: 0, top, width, height, overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          left: x,
          top: -height * 0.2,
          width: width * 0.55,
          height: height * 1.4,
          transform: "skewX(-18deg)",
          background:
            "linear-gradient(90deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.55) 45%, rgba(255,255,255,0.8) 50%, rgba(255,255,255,0.55) 55%, rgba(255,255,255,0) 100%)",
        }}
      />
    </div>
  );
};

// ---------------------------------------------------------------------------
// Shockwave: expanding ring on the biggest moment (lands with the shake + boom).
// ---------------------------------------------------------------------------
const Shockwave: React.FC<{ t: number; cx: number; cy: number }> = ({ t, cx, cy }) => {
  const { fps } = useVideoConfig();
  const f = useSince(t);
  const total = Math.round(timing.shockLen * fps);
  if (f < 0 || f > total) return null;
  const p = interpolate(f, [0, total], [0, 1], { ...clamp, easing: (x) => 1 - Math.pow(1 - x, 3) });
  const rings = [0, 0.12].map((lag, i) => {
    const q = Math.max(0, p - lag) / (1 - lag);
    const r = 40 + q * 760;
    return (
      <div
        key={i}
        style={{
          position: "absolute",
          left: cx - r,
          top: cy - r,
          width: r * 2,
          height: r * 2,
          borderRadius: "50%",
          border: `${Math.max(2, 34 * (1 - q))}px solid rgba(255,255,255,${0.9 * (1 - q)})`,
          boxShadow: `0 0 40px rgba(255,229,0,${0.6 * (1 - q)})`,
        }}
      />
    );
  });
  return <>{rings}</>;
};

// ---------------------------------------------------------------------------
// End card: red pill slides up with a ringing bell.
// ---------------------------------------------------------------------------
const END_LEN = timing.endCard;

const EndCard: React.FC<{ text: string; at?: number; len?: number }> = ({ text, at, len }) => {
  const { fps, durationInFrames, height } = useVideoConfig();
  const frame = useCurrentFrame();
  const total = Math.round((len || END_LEN) * fps);
  const start = at != null ? Math.round(at * fps) : durationInFrames - Math.round(END_LEN * fps);
  const f = frame - start;
  if (!text || f < 0 || f > total) return null;
  // looping short: the card slides away before the loop seam
  const leave = at != null ? Math.min(1, Math.max(0, (total - f) / (0.25 * fps))) : 1;
  const s = spring({ frame: f, fps, config: { damping: 11, stiffness: 170 } }) * leave;
  const bell = Math.sin(f / fps * 22) * 18 * Math.max(0, 1 - f / (1.2 * fps));
  const press = f > 0.9 * fps && f < 1.1 * fps ? 0.94 : 1;
  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        top: height - 360 + (1 - s) * 420,
        display: "flex",
        justifyContent: "center",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 22,
          padding: "26px 52px",
          borderRadius: 999,
          background: "linear-gradient(180deg, #FF2D2D, #D90000)",
          boxShadow: "0 12px 0 #7A0000, 0 20px 40px rgba(0,0,0,0.5)",
          transform: `scale(${press})`,
        }}
      >
        <span style={{ fontFamily: EMOJI_FONT, fontSize: 74, transform: `rotate(${bell}deg)`, display: "inline-block" }}>
          🔔
        </span>
        <span style={{ fontFamily: "Montserrat", fontWeight: 800, fontSize: 68, color: "#fff", letterSpacing: 1 }}>
          {text}
        </span>
      </div>
    </div>
  );
};

export const Overlay: React.FC<OverlayProps> = (p) => {
  useFonts();
  const keyY = p.keywordY ?? p.gameTop + p.gameHeight * 0.16;
  return (
    <AbsoluteFill style={{ backgroundColor: "transparent" }}>
      {p.cuts.map((t, i) => (
        <CutStreak key={`c${i}`} t={t} top={p.gameTop} height={p.gameHeight} />
      ))}
      {p.hits.map((t, i) => (
        <Shockwave key={`h${i}`} t={t} cx={p.width / 2} cy={p.gameTop + p.gameHeight * 0.45} />
      ))}
      {p.keywords.map((k, i) => (
        <KeywordPop key={`k${i}`} k={k} y={keyY} index={i} />
      ))}
      {p.emojis.map((e, i) => (
        <EmojiPop key={`e${i}`} e={e} y={p.captionY} seed={i}
          side={p.gameHeight > p.height * 0.9 ? (i % 2 ? 1 : -1) : 0} />
      ))}
      <FunLayer fx={p.fx || []} stickers={p.stickers || []} top={p.gameTop} height={p.gameHeight} />
      <CardsLayer cards={p.cards || []} marks={p.marks || []} L={p} />
      {p.look === "venom" ? (
        p.endCard ? <SubscribeEnd L={p} seconds={timing.endCard} duration={p.duration} /> : null
      ) : (
        <EndCard text={p.endCard} at={p.endCardAt} len={p.endCardLen} />
      )}
    </AbsoluteFill>
  );
};

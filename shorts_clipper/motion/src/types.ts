export type Keyword = { t: number; text: string; color?: string };
export type EmojiBurst = { t: number; emoji: string };
export type Mark = { t: number; mark: string };
/** Venom-style UI cards. d = seconds on screen. */
export type Card = {
  t: number;
  d: number;
  kind: "info" | "list" | "comment" | "sticker" | "tag";
  title?: string;
  sub?: string;
  n?: number;
  items?: string[];
  text?: string;
  /** One emoji for the card's icon chip. */
  icon?: string;
  /** Talking head: the head's box [x, y, w, h] while the card is up; the card goes where this isn't. */
  face?: [number, number, number, number];
};

/** Fun layer screen effect (FUN_FX=on). d = seconds. */
export type FunFx = { t: number; d: number; fx: "impact" | "glitch" | "vhs" | "light-leak" | "speed-lines" };
/** Animated sticker: Noto emoji (Lottie JSON) or a GIPHY GIF; src is under assets/. */
export type Sticker = { t: number; d: number; kind: "lottie" | "gif"; src: string; w?: number; h?: number; label?: string;
  /** GIPHY sticker (transparent cut-out) rather than a rectangular GIF. */ cut?: boolean;
  /** Screen place (px, top-left) and width, picked clear of everything else. */ x?: number; y?: number; size?: number };

export type OverlayProps = {
  fps: number;
  duration: number; // seconds
  width: number;
  height: number;
  /** Where the gameplay band starts (below the facecam) and how tall it is. */
  gameTop: number;
  gameHeight: number;
  /** Caption baseline (emoji bursts rise from here). */
  captionY: number;
  /** Top of the keyword pop-ups. */
  keywordY?: number;
  keywords: Keyword[];
  emojis: EmojiBurst[];
  /** Jump-cut times: a light streak hides the cut. */
  cuts: number[];
  /** The single biggest moment: shockwave ring. */
  hits: number[];
  /** Follow card over the last seconds ("" = none). */
  endCard: string;
  /** Looping short: the follow card starts here (seconds) and leaves after endCardLen, before the loop seam. */
  endCardAt?: number;
  endCardLen?: number;
  /** ? / ! bursts beside the action. */
  marks?: Mark[];
  /** Venom-style UI cards (info, list, comment, sticker, tag). */
  cards?: Card[];
  /** "venom" = clean UI look (subscribe end card); "classic" = the punchy look. */
  look?: string;
  /** Fun layer (FUN_FX=on): screen effects and animated stickers. */
  fx?: FunFx[];
  stickers?: Sticker[];
};

export const defaultProps: OverlayProps = {
  fps: 60,
  duration: 8,
  width: 1080,
  height: 1920,
  gameTop: 768,
  gameHeight: 1152,
  captionY: 1480,
  keywords: [
    { t: 0.6, text: "KYA SCENE HAI!" },
    { t: 3.2, text: "BHAAG!", color: "#FF3B3B" },
  ],
  emojis: [{ t: 1.8, emoji: "😂" }, { t: 4.5, emoji: "💀" }],
  cuts: [2.5],
  hits: [3.2],
  endCard: "FOLLOW KARO",
  marks: [{ t: 5.2, mark: "?" }],
  look: "venom",
  cards: [
    { t: 0.8, d: 2.6, kind: "info", n: 1, title: "GROUNDED", sub: "Backyard survival · PS5" },
    { t: 2.0, d: 2.2, kind: "sticker", text: "100% REAL" },
    { t: 3.6, d: 3.0, kind: "list", title: "KAUN JEETEGA?", items: ["Spider", "Main", "Koi nahi"] },
    { t: 5.0, d: 2.2, kind: "tag", text: "LEVEL 12" },
    { t: 6.0, d: 2.0, kind: "comment", text: "DARR" },
  ],
};

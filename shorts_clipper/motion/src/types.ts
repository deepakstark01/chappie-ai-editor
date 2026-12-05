export type Keyword = { t: number; text: string; color?: string };
export type EmojiBurst = { t: number; emoji: string };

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
};

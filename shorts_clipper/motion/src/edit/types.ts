import type { Node } from "./Html";
export type Word = { text: string; t: number; key?: boolean };
export type Face = { family: string; weight: number; italic?: boolean };
export type Look = {
  id: string; big: Face; small: Face; upper: boolean; ratio: number; tracking: number;
  ink: string; accent: string; accent2: string; bg: [string, string]; bgInk: string;
  pattern: "glow" | "grid" | "paper" | "dots" | "rays" | "plain"; fill: "flat" | "metal" | "outline"; enter: "blur" | "rise" | "slam" | "wipe";
};
export type Item = { icon: string; label: string; t: number };
export type FreeScene = {
  bg: { style: string; from: string; to: string; light: string }; camera: string;
  objects: { file: string; t: number; x: number; y: number; size: number; depth: number; tilt: number; enter: string; after: string }[];
  text: { words: Word[]; x: number; y: number; px: number; stack: boolean; style: string; enter: string }[];
};
export type Scene = {
  type: "focus" | "screen" | "objects" | "warning" | "behind" | "stat" | "cta" | "free";
  t: number; d: number; words: Word[]; items?: Item[]; number?: string; top?: number; variant?: number; kind?: string; mode?: string; page?: Node; floor?: number; h?: number; free?: FreeScene; handle?: string;
};
export type Block = { t: number; d: number; words: Word[]; dy?: number; tree?: Node; six?: string; n?: number; accent?: string };
export type EditProps = {
  fps: number; duration: number; width: number; height: number; look: Look;
  layer: "captions" | "scene" | "behind"; regionY: number; regionH: number; captionY: number;
  check?: boolean; shade?: { t: number; d: number }[]; blocks: Block[]; scenes: Scene[];
};

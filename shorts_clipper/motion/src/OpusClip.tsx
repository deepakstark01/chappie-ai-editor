// One Opus Motion Library motion (vendored in ./opus, MIT) rendered as its own short composition, so the
// motion sees its own durationInFrames and 30 fps exactly as the library designed it. render_opus.mjs
// renders every planned motion to a transparent ProRes 4444 .mov; cards/opus pass overlays it with ffmpeg.
import React from "react";
import { AbsoluteFill } from "remotion";
import { registry } from "./opus";

export type OpusClipProps = {
  id: string;
  props: Record<string, unknown>;
  frames: number;
  width: number;
  height: number;
  /** px to move the whole motion down (e.g. the subscribe card into the lower third) */
  shiftY?: number;
  /** scale of the whole motion around the frame centre (before the shift) */
  scale?: number;
};

export const opusDefault: OpusClipProps = {
  id: "comic-burst",
  props: { backdrop: "none" },
  frames: 60,
  width: 1080,
  height: 1920,
};

export const OpusClip: React.FC<OpusClipProps> = ({ id, props, shiftY = 0, scale = 1 }) => {
  const def = registry[id];
  if (!def) return null;
  const C = def.component as React.FC<Record<string, unknown>>;
  return (
    <AbsoluteFill style={{ backgroundColor: "transparent", transform: shiftY || scale !== 1 ? `translateY(${shiftY}px) scale(${scale})` : undefined }}>
      <C {...def.defaultProps} {...props} />
    </AbsoluteFill>
  );
};

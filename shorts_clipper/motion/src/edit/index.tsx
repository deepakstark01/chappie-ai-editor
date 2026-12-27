import React from "react";
import { Composition, registerRoot } from "remotion";
import { Detail } from "./Detail";
import { Edit } from "./Edit";
import { Page } from "./Html";
import { Kit } from "./Kit";
import { Caps, Long } from "./Long";
import { Pin } from "./Pin";
import type { EditProps } from "./types";

registerRoot(() => (
  <>
  <Composition id="Page" component={Page as unknown as React.FC<Record<string, unknown>>} width={1080} height={1920} fps={30} durationInFrames={120} defaultProps={{}} />
  <Composition id="Caps" component={Caps as unknown as React.FC<Record<string, unknown>>} width={1920} height={300} fps={30} durationInFrames={30} defaultProps={{}}
    calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, Math.round((props as { d: number }).d * 30)) })} />
  <Composition id="Long" component={Long as unknown as React.FC<Record<string, unknown>>} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={{}}
    calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, Math.round((props as { d: number }).d * 30)) })} />
  <Composition id="Pin" component={Pin as unknown as React.FC<Record<string, unknown>>} width={700} height={520} fps={30} durationInFrames={30} defaultProps={{}}
    calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, Math.round((props as { d: number }).d * 30)), ...((props as { kind?: string }).kind === "panel" ? { width: 664, height: 644 } : {}) })} />
  <Composition id="Detail" component={Detail as unknown as React.FC<Record<string, unknown>>} width={1080} height={800} fps={30} durationInFrames={30} defaultProps={{}}
    calculateMetadata={({ props }) => { const x = props as { d: number; h: number }; return { durationInFrames: Math.max(1, Math.round(x.d * 30)), height: x.h + 50 }; }} />
  <Composition id="Kit" component={Kit as unknown as React.FC<Record<string, unknown>>} width={1080} height={800} fps={30} durationInFrames={30} defaultProps={{}}
    calculateMetadata={({ props }) => { const x = props as { d: number; h: number; place: string; spot?: { cw: number; ch: number } }; return { durationInFrames: Math.max(1, Math.round(x.d * 30)), ...(x.spot ? { width: x.spot.cw, height: x.spot.ch } : x.place === "top" ? { width: 1080, height: x.h + 50 } : { width: 1920, height: 1080 }) }; }} />
  <Composition id="Edit" component={Edit as unknown as React.FC<Record<string, unknown>>} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={{}}
    calculateMetadata={({ props }) => {
      const p = props as unknown as EditProps;
      return { fps: p.fps, width: p.width, height: p.regionH, durationInFrames: Math.max(1, Math.round(p.duration * p.fps)) };
    }} />
  </>
));

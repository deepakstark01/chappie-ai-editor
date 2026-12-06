import { Composition } from "remotion";
import { Overlay } from "./Overlay";
import { defaultProps, OverlayProps } from "./types";
import { OpusClip, OpusClipProps, opusDefault } from "./OpusClip";

export const Root: React.FC = () => (
  <>
  <Composition
    id="Overlay"
    component={Overlay}
    defaultProps={defaultProps}
    width={defaultProps.width}
    height={defaultProps.height}
    fps={defaultProps.fps}
    durationInFrames={Math.round(defaultProps.duration * defaultProps.fps)}
    calculateMetadata={({ props }: { props: OverlayProps }) => ({
      fps: props.fps,
      width: props.width,
      height: props.height,
      durationInFrames: Math.max(1, Math.round(props.duration * props.fps)),
    })}
  />
  <Composition
    id="Opus"
    component={OpusClip as unknown as React.FC<Record<string, unknown>>}
    defaultProps={opusDefault as unknown as Record<string, unknown>}
    width={opusDefault.width}
    height={opusDefault.height}
    fps={30}
    durationInFrames={opusDefault.frames}
    calculateMetadata={({ props }: { props: Record<string, unknown> }) => {
      const p = props as unknown as OpusClipProps;
      return { fps: 30, width: p.width, height: p.height, durationInFrames: Math.max(1, Math.round(p.frames)) };
    }}
  />
  </>
);

import { Composition } from "remotion";
import { Overlay } from "./Overlay";
import { defaultProps, OverlayProps } from "./types";

export const Root: React.FC = () => (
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
);

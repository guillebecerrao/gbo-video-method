import React from "react";
import { AbsoluteFill, Img, Sequence, staticFile } from "remotion";

// Cover as the first frame(s) of the video (BL-010). `cover` is relative to --public-dir (reel_render.py copies the
// chosen cover-9x16 / thumb-16x9 / cover-4x5 there, by aspect ratio); `coverFrames` frames of it open the video and the whole composition plays
// after them in a Sequence, so its props (captions, cards, zooms…) stay in content time and the audio of the video
// shifts with it. Without `cover` or with coverFrames 0 the composition renders exactly as before.
export type CoverLeadProps = { cover?: string | null; coverFrames?: number };

export const coverFramesOf = (p: CoverLeadProps): number =>
  p.cover ? Math.max(0, Math.round(p.coverFrames ?? 1)) : 0;

export function withCover<P extends object>(Comp: React.ComponentType<P>): React.FC<P & CoverLeadProps> {
  const WithCover: React.FC<P & CoverLeadProps> = (props) => {
    const n = coverFramesOf(props);
    if (!n || !props.cover) return <Comp {...props} />;
    return (
      <AbsoluteFill style={{ backgroundColor: "#000" }}>
        <Sequence durationInFrames={n} name="Cover">
          <Img src={staticFile(props.cover)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
        </Sequence>
        <Sequence from={n} name="Video">
          <Comp {...props} />
        </Sequence>
      </AbsoluteFill>
    );
  };
  WithCover.displayName = `withCover(${Comp.displayName ?? Comp.name ?? "Component"})`;
  return WithCover;
}

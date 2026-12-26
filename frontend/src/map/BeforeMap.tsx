import { Map as MapLibre } from "maplibre-gl";
import { type CSSProperties, useCallback, useState } from "react";

import type { Outline } from "../api/types";
import { type Background, withBackground } from "./basemap";
import { showArea, style } from "./layers";
import { cameraOf, showTerrain } from "./terrain";
import { type Picture, requestFor, showPicture } from "./resultLayers";

interface Props {
  /** The map that the user moves. This one follows it. */
  main: MapLibre;
  picture: Picture;
  outline: Outline | null;
  background: Background;
  /** In 3D, like the main map. */
  raised: boolean;
}

/** A second map over the first one, cut off at the slider. */
export function BeforeMap({ main, picture, outline, background, raised }: Props) {
  const [at, setAt] = useState(50);

  const create = useCallback(
    (container: HTMLDivElement | null) => {
      if (!container) return;
      const map = new MapLibre({
        container,
        style: withBackground(style, background),
        ...cameraOf(main),
        centerClampedToGround: false, // the main map says how high it is
        interactive: false,
        attributionControl: false, // the map below has it
        renderWorldCopies: false,
        transformRequest: requestFor,
      });
      const follow = () => {
        map.jumpTo({ ...cameraOf(main), elevation: main.getCenterElevation() });
      };
      map.once("load", () => {
        if (raised) showTerrain(map, true);
        follow();
        showPicture(map, picture);
        showArea(map, outline);
      });
      const following = main.on("move", follow);
      return () => {
        following.unsubscribe();
        map.remove();
      };
    },
    [main, picture, outline, background, raised],
  );

  return (
    <div className="compare" style={{ "--at": at / 100 } as CSSProperties}>
      <div ref={create} className="map before" aria-hidden />
      <div className="divider" aria-hidden />
      <span className="side-name" aria-hidden>
        Before
      </span>
      <input
        type="range"
        min={0}
        max={100}
        value={at}
        aria-label="How much of the photo before the fire to show"
        onChange={(event) => {
          setAt(Number(event.target.value));
        }}
      />
    </div>
  );
}

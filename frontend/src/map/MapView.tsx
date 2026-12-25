import "maplibre-gl/dist/maplibre-gl.css";

import type { Geometry, Polygon } from "geojson";
import {
  GPUInitializationError,
  Map as MapLibre,
  NavigationControl,
  type PaddingOptions,
  ScaleControl,
  setWorkerUrl,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useCallback, useEffect, useEffectEvent, useState } from "react";

import type { AssetShapes, Explanation, Fire, Outline } from "../api/types";
import { areaKm2 } from "../area/size";
import { BackgroundChoice } from "./BackgroundChoice";
import { type Background, showBackground, withBackground } from "./basemap";
import { BeforeMap } from "./BeforeMap";
import { startDrawing } from "./draw";
import { type Bounds, boundsOf, FIRE_LAYERS, showArea, showFires, style } from "./layers";
import {
  type Picture,
  requestFor,
  showAssets,
  showHeat,
  showPicture,
  showSquares,
  type Square,
  SQUARES,
} from "./resultLayers";

export type { Bounds };

// MapLibre looks for its worker next to its own file, where a bundled app does not have it.
setWorkerUrl(workerUrl);

// Newfoundland and Labrador
const START: Bounds = [-67.9, 46.5, -52.5, 60.5];
const NO_SQUARES: Square[] = [];
const SMALL = 640; // px, the width of a map with less room

// Every step has a map of its own. The next one starts where the last one was.
let lastView = START;
let lastBackground: Background = "plain";

export interface MapViewProps {
  fires?: Fire[];
  outline: Outline | null;
  /** What to zoom to. null leaves the view alone. */
  focus: Geometry | null;
  drawing?: boolean;
  onView?: (view: Bounds) => void;
  onPick?: (fireId: number) => void;
  /** Size of the drawing so far in km², null before it is a surface. */
  onSketch?: (km2: number | null) => void;
  onDrawn?: (shape: Polygon) => void;
  /** The layer of a finished job. */
  picture?: Picture | null;
  /** What to show left of the slider, for comparing. */
  before?: Picture | null;
  squares?: Square[];
  onSquare?: (tileId: string) => void;
  assets?: AssetShapes | null;
  heat?: Explanation | null;
}

const NO_FIRES: Fire[] = [];

/** What the map shows, within the limits that the API accepts. */
function viewOf(map: MapLibre): Bounds {
  const seen = map.getBounds();
  const round = (degrees: number, limit: number) =>
    Math.max(-limit, Math.min(limit, Math.round(degrees * 1000) / 1000));
  return [
    round(seen.getWest(), 180),
    round(seen.getSouth(), 90),
    round(seen.getEast(), 180),
    round(seen.getNorth(), 90),
  ];
}

/** Room around the area. On a small map the key is at the top, and there is less to spare. */
function paddingOf(map: MapLibre): PaddingOptions {
  const { clientWidth, clientHeight } = map.getContainer();
  const small = clientWidth < SMALL;
  const side = Math.min(64, clientWidth / 12, clientHeight / 8);
  return {
    top: small ? Math.min(104, clientHeight / 3) : side,
    bottom: small ? 56 : side,
    left: side,
    right: side,
  };
}

/** Open or close the credit. Its button is always there. */
function showCredit(container: HTMLElement, open: boolean): void {
  container
    .querySelector(".maplibregl-ctrl-attrib.maplibregl-compact")
    ?.classList.toggle("maplibregl-compact-show", open);
}

/** The map that fills its container. */
export function MapView(props: MapViewProps) {
  const { fires = NO_FIRES, outline, focus, drawing = false } = props;
  const { picture = null, before = null, squares = NO_SQUARES, assets = null, heat = null } = props;
  const [blocked, setBlocked] = useState(false);
  const [map, setMap] = useState<MapLibre | null>(null); // set when it is ready for data
  const [background, setBackground] = useState(lastBackground);

  // React calls this with the element when it is on the page, and the returned function when
  // it goes away.
  const create = useCallback((container: HTMLDivElement | null) => {
    if (!container) return;
    let made: MapLibre;
    try {
      made = new MapLibre({
        container,
        style: withBackground(style, lastBackground),
        bounds: lastView,
        renderWorldCopies: false,
        transformRequest: requestFor,
      });
    } catch (error) {
      if (!(error instanceof GPUInitializationError)) throw error;
      setBlocked(true);
      return;
    }
    made.addControl(new NavigationControl({ visualizePitch: true }), "top-right");
    made.addControl(new ScaleControl(), "bottom-left");
    // MapLibre keeps the credit open until somebody drags the map. On a small map, where it
    // covers a third, moving to a fire closes it too.
    made.on("movestart", () => {
      if (container.clientWidth < SMALL) showCredit(container, false);
    });
    made.once("load", () => {
      setMap(made);
    });
    return () => {
      setMap(null);
      made.remove();
    };
  }, []);

  const onView = useEffectEvent(() => {
    if (!map) return;
    lastView = viewOf(map);
    props.onView?.(lastView);
  });
  const onPick = useEffectEvent((id: number) => props.onPick?.(id));
  const onSquare = useEffectEvent((id: string) => props.onSquare?.(id));
  const onSketch = useEffectEvent((km2: number | null) => props.onSketch?.(km2));
  const onDrawn = useEffectEvent((shape: Polygon) => props.onDrawn?.(shape));

  useEffect(() => {
    if (!map) return;
    const canvas = map.getCanvas();
    const listeners = [
      map.on("moveend", () => {
        onView();
      }),
      map.on("click", FIRE_LAYERS, (event) => {
        // The smallest fire is on top, because the list starts with the largest.
        const id: unknown = event.features?.[0]?.properties.id;
        if (typeof id === "number") onPick(id);
      }),
      map.on("click", SQUARES, (event) => {
        const id: unknown = event.features?.[0]?.properties.id;
        if (typeof id === "string") onSquare(id);
      }),
      map.on("mouseenter", FIRE_LAYERS, () => {
        canvas.style.cursor = "pointer";
      }),
      map.on("mouseleave", FIRE_LAYERS, () => {
        canvas.style.cursor = "";
      }),
    ];
    onView();
    return () => {
      for (const listener of listeners) listener.unsubscribe();
    };
  }, [map]);

  useEffect(() => {
    if (map) showFires(map, fires);
  }, [map, fires]);

  useEffect(() => {
    if (map) showArea(map, outline);
  }, [map, outline]);

  useEffect(() => {
    if (map) showPicture(map, picture);
  }, [map, picture]);

  useEffect(() => {
    if (map) showSquares(map, squares);
  }, [map, squares]);

  useEffect(() => {
    if (map) showAssets(map, assets);
  }, [map, assets]);

  useEffect(() => {
    if (map) showHeat(map, heat);
  }, [map, heat]);

  useEffect(() => {
    if (map && focus) map.fitBounds(boundsOf(focus), { padding: paddingOf(map), maxZoom: 12 });
  }, [map, focus]);

  useEffect(() => {
    if (!map || !drawing) return;
    return startDrawing(map, {
      onSketch: (shape) => {
        onSketch(shape && areaKm2(shape));
      },
      onDrawn: (shape) => {
        onDrawn(shape);
      },
    });
  }, [map, drawing]);

  function changeBackground(next: Background) {
    lastBackground = next;
    setBackground(next);
    if (!map) return;
    showBackground(map, next);
    showCredit(map.getContainer(), true); // it can be another source now
  }

  if (blocked) {
    return (
      <p role="alert" className="map-blocked">
        This browser cannot draw the map. Turn on hardware acceleration in the browser settings, or
        open TerraScan in another browser.
      </p>
    );
  }
  return (
    <>
      {/* MapLibre makes its canvas a region with the name "Map". */}
      <div ref={create} className="map" />
      {map && before && (
        <BeforeMap
          key={before.layer.tiles}
          main={map}
          picture={before}
          outline={outline}
          background={background}
        />
      )}
      {map && <BackgroundChoice shown={background} onShow={changeBackground} />}
    </>
  );
}

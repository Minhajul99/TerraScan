import "maplibre-gl/dist/maplibre-gl.css";

import type { Geometry, Position } from "geojson";
import {
  GPUInitializationError,
  Map as MapLibre,
  type MapMouseEvent,
  NavigationControl,
  type PaddingOptions,
  type PointLike,
  ScaleControl,
  setWorkerUrl,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { type ReactNode, useCallback, useEffect, useEffectEvent, useState } from "react";

import type { AssetShapes, Explanation, Fire, Outline } from "../api/types";
import type { Sketch } from "../area/sketch";
import { BackgroundChoice } from "./BackgroundChoice";
import { type Background, showBackground, withBackground } from "./basemap";
import { BeforeMap } from "./BeforeMap";
import { type Bounds, boundsOf } from "./bounds";
import { FireTip, type Spot } from "./FireTip";
import { FIRE_LAYERS, hoverFire, showArea, showFires, style } from "./layers";
import { MapPopup } from "./MapPopup";
import { addMarks, pulse } from "./marks";
import {
  ASSET_LAYERS,
  breathe,
  type Picture,
  requestFor,
  showAssets,
  showHeat,
  showPicture,
  showSquares,
  type Square,
  SQUARES,
} from "./resultLayers";
import { cameraOf, showTerrain, tilt } from "./terrain";
import { useSketch } from "./useSketch";

export type { Bounds };

// MapLibre looks for its worker next to its own file, where a bundled app does not have it.
setWorkerUrl(workerUrl);

// Newfoundland and Labrador
const START: Bounds = [-67.9, 46.5, -52.5, 60.5];
const NO_SQUARES: Square[] = [];
const NEAR = 5; // px around a click, because roads are thin
const SMALL = 640; // px, the width of a map with less room

// Every step has a map of its own. The next one starts where the last one was.
let lastCamera: ReturnType<typeof cameraOf> | null = null;
let lastBackground: Background = "street";
let lastRaised = false;

/** A place that the user clicked, with the building or road that is there. */
export interface Place {
  lng: number;
  lat: number;
  asset: { kind: "building" | "road"; severity: number } | null;
}

export interface MapViewProps {
  fires?: Fire[];
  outline: Outline | null;
  /** What to zoom to. null leaves the view alone. */
  focus: Geometry | null;
  /** The area that the user draws now. */
  sketch?: Sketch | null;
  pointer?: Position | null;
  onSketch?: (sketch: Sketch) => void;
  onPointer?: (at: Position | null) => void;
  /** The fire to light up, and the one that the mouse is on. */
  hovered?: number | null;
  onHover?: (fireId: number | null) => void;
  /** What to say about a place that the user clicks. Without it a click says nothing. */
  describe?: ((place: Place) => ReactNode) | null;
  onView?: (view: Bounds) => void;
  onPick?: (fireId: number) => void;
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
  const { fires = NO_FIRES, outline, focus, sketch = null, pointer = null, hovered = null } = props;
  const { describe = null } = props;
  const { picture = null, before = null, squares = NO_SQUARES, assets = null, heat = null } = props;
  const [blocked, setBlocked] = useState(false);
  const [map, setMap] = useState<MapLibre | null>(null); // set when it is ready for data
  const [background, setBackground] = useState(lastBackground);
  const [raised, setRaised] = useState(lastRaised); // in 3D
  const [tip, setTip] = useState<Spot | null>(null);
  const [place, setPlace] = useState<Place | null>(null);
  const drawing = sketch !== null;

  // React calls this with the element when it is on the page, and the returned function when
  // it goes away.
  const create = useCallback((container: HTMLDivElement | null) => {
    if (!container) return;
    let made: MapLibre;
    try {
      made = new MapLibre({
        container,
        style: withBackground(style, lastBackground),
        ...(lastCamera ?? { bounds: START }),
        renderWorldCopies: false,
        transformRequest: requestFor,
      });
    } catch (error) {
      if (!(error instanceof GPUInitializationError)) throw error;
      setBlocked(true);
      return;
    }
    made.addControl(new NavigationControl(), "top-right");
    made.addControl(new ScaleControl(), "bottom-left");
    // MapLibre keeps the credit open until somebody drags the map. On a small map, where it
    // covers a third, moving to a fire closes it too.
    made.on("movestart", () => {
      if (container.clientWidth < SMALL) showCredit(container, false);
    });
    made.once("load", () => {
      addMarks(made);
      if (lastRaised) showTerrain(made, true);
      setMap(made);
    });
    return () => {
      setMap(null);
      made.remove();
    };
  }, []);

  const onView = useEffectEvent(() => {
    if (!map) return;
    lastCamera = cameraOf(map);
    props.onView?.(viewOf(map));
  });
  // Tilting by hand raises the ground as well, and looking straight down lays it flat.
  const onTilted = useEffectEvent(() => {
    if (map) raise(map.getPitch() > 0);
  });
  const onPick = useEffectEvent((id: number) => props.onPick?.(id));
  const onSquare = useEffectEvent((id: string) => props.onSquare?.(id));
  const onHover = useEffectEvent((id: number | null, at: Spot | null) => {
    if (!map || drawing) return;
    map.getCanvas().style.cursor = id === null ? "" : "pointer";
    setTip(at);
    if (id !== hovered) props.onHover?.(id);
  });
  const onPlace = useEffectEvent(({ point, lngLat }: MapMouseEvent) => {
    if (!map || !describe) return;
    const around: [PointLike, PointLike] = [
      [point.x - NEAR, point.y - NEAR],
      [point.x + NEAR, point.y + NEAR],
    ];
    const found = map.queryRenderedFeatures(around, { layers: ASSET_LAYERS })[0]?.properties;
    const kind: unknown = found?.kind;
    setPlace({
      lng: lngLat.lng,
      lat: lngLat.lat,
      asset:
        kind === "building" || kind === "road" ? { kind, severity: Number(found?.severity) } : null,
    });
  });

  useEffect(() => {
    if (!map) return;
    const listeners = [
      map.on("moveend", () => {
        onView();
      }),
      map.on("pitchend", () => {
        onTilted();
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
      map.on("click", (event) => {
        onPlace(event);
      }),
      map.on("mousemove", FIRE_LAYERS, (event) => {
        const id: unknown = event.features?.[0]?.properties.id;
        if (typeof id === "number") onHover(id, { x: event.point.x, y: event.point.y });
      }),
      map.on("mouseleave", FIRE_LAYERS, () => {
        onHover(null, null);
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
    if (map) hoverFire(map, hovered);
  }, [map, hovered]);

  useEffect(() => {
    if (map) showArea(map, outline);
  }, [map, outline]);

  useEffect(() => {
    if (map) showPicture(map, picture);
  }, [map, picture]);

  useEffect(() => {
    if (map) showSquares(map, squares);
  }, [map, squares]);

  const working = squares.some(({ status }) => status === "running");
  useEffect(() => (map && working ? breathe(map) : undefined), [map, working]);

  useEffect(() => {
    if (!map) return;
    showAssets(map, assets);
    return assets?.features.length ? pulse(map) : undefined;
  }, [map, assets]);

  useEffect(() => {
    if (map) showHeat(map, heat);
  }, [map, heat]);

  useEffect(() => {
    if (map && focus) map.fitBounds(boundsOf(focus), { padding: paddingOf(map), maxZoom: 12 });
  }, [map, focus]);

  useEffect(() => {
    // The first click of a drawing must not land on a link in the credit.
    const container = map?.getContainer();
    if (drawing && container && container.clientWidth < SMALL) showCredit(container, false);
  }, [map, drawing]);

  useSketch(map, {
    sketch,
    pointer,
    onSketch: (next) => props.onSketch?.(next),
    onPointer: (at) => props.onPointer?.(at),
  });

  function raise(on: boolean) {
    if (!map || on === raised) return;
    lastRaised = on;
    setRaised(on);
    showTerrain(map, on);
    if (on) showCredit(map.getContainer(), true); // it has one source more now
  }

  function changeBackground(next: Background) {
    lastBackground = next;
    setBackground(next);
    if (!map) return;
    showBackground(map, next);
    showCredit(map.getContainer(), true); // it can be another source now
  }

  const underMouse = tip && !drawing && fires.find(({ properties }) => properties.id === hovered);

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
          raised={raised}
        />
      )}
      {tip && underMouse && <FireTip fire={underMouse.properties} at={tip} />}
      {map && place && describe && (
        <MapPopup
          map={map}
          lng={place.lng}
          lat={place.lat}
          onClose={() => {
            setPlace(null);
          }}
        >
          {describe(place)}
        </MapPopup>
      )}
      {map && <BackgroundChoice shown={background} onShow={changeBackground} />}
      {map && (
        <button
          type="button"
          className="raise"
          aria-pressed={raised}
          title={raised ? "Look straight down" : "Tilt the map and show the hills"}
          onClick={() => {
            if (!raised) raise(true);
            tilt(map, !raised); // when it is flat again, the hills go
          }}
        >
          3D
        </button>
      )}
    </>
  );
}

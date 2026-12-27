import type { Feature, Polygon } from "geojson";
import type {
  GeoJSONSource,
  LayerSpecification,
  Map as MapLibre,
  RequestParameters,
} from "maplibre-gl";

import { authHeaders } from "../api/token";
import type { AssetShapes, Corners, Explanation, ResultLayer, TileStatus } from "../api/types";
import { API_URL } from "../apiUrl";
import { INK, READY, WHITE, WORKING } from "./colours";
import { SIGNAL } from "./marks";

/** A layer of a finished job. */
export interface Picture {
  layer: ResultLayer;
  /** West, south, east, north. Nothing is asked outside it. */
  bounds: [number, number, number, number];
}

const NOTHING = { type: "FeatureCollection" as const, features: [] };
export const PICTURE = "picture";
const HEAT = "heat";
const LOW = 2; // the class of "possibly affected"

export const SQUARES = "squares";
const WORKED_ON = "squares-worked-on";
const BRIGHT = 0.85;
const DIM = 0.4;
const BREATH_MS = 1200;

const possible = ["==", ["get", "severity"], LOW] as const;
const is = (kind: string) => ["==", ["get", "kind"], kind] as const;

/** The squares of the grid, then buildings and roads. They stay empty until there are results. */
export const resultSources = {
  squares: { type: "geojson" as const, data: NOTHING },
  assets: { type: "geojson" as const, data: NOTHING },
};

export const resultLayers: LayerSpecification[] = [
  {
    id: SQUARES,
    type: "fill",
    source: "squares",
    paint: {
      "fill-color": [
        "match",
        ["get", "status"],
        ["done", "part"],
        READY,
        "failed",
        INK,
        WHITE,
      ],
      "fill-opacity": [
        "match",
        ["get", "status"],
        "done",
        0.6,
        "part",
        0.25,
        "failed",
        0.55,
        "waiting",
        0.45,
        0, // only the edge, but it still reacts to a click
      ],
    },
  },
  {
    id: WORKED_ON,
    type: "fill",
    source: "squares",
    filter: ["==", ["get", "status"], "running"],
    paint: {
      "fill-color": WORKING,
      "fill-opacity": BRIGHT,
      "fill-opacity-transition": { duration: BREATH_MS },
    },
  },
  {
    id: "square-casings", // for dark ground, such as satellite images
    type: "line",
    source: "squares",
    paint: {
      "line-color": WHITE,
      "line-opacity": 0.6,
      "line-width": ["case", ["get", "selected"], 7, 3],
    },
  },
  {
    id: "square-edges",
    type: "line",
    source: "squares",
    paint: { "line-color": INK, "line-width": ["case", ["get", "selected"], 4, 1] },
  },
];

const symbol = { "icon-allow-overlap": true, "icon-ignore-placement": true } as const;
// From half its size to around a whole house.
const growing = (scale: number) =>
  ["interpolate", ["linear"], ["zoom"], 12, 0.5 * scale, 15, scale, 18, 2.5 * scale] as never;

/** Bright lines on dark casings, and hexagons (marks.ts). They show on every colour of the map. */
export const assetLayers: LayerSpecification[] = [
  {
    id: "road-glow",
    type: "line",
    source: "assets",
    filter: ["all", is("road"), ["!", possible]] as never,
    paint: { "line-color": SIGNAL, "line-width": 12, "line-blur": 10, "line-opacity": 0.6 },
  },
  {
    id: "road-edges",
    type: "line",
    source: "assets",
    filter: is("road") as never,
    paint: { "line-color": INK, "line-width": 5 },
  },
  {
    id: "roads-likely",
    type: "line",
    source: "assets",
    filter: ["all", is("road"), ["!", possible]] as never,
    paint: { "line-color": SIGNAL, "line-width": 2.25 },
  },
  {
    id: "roads-possible",
    type: "line",
    source: "assets",
    filter: ["all", is("road"), possible] as never,
    paint: { "line-color": WHITE, "line-width": 2, "line-dasharray": [1.5, 1.5] },
  },
  {
    // From far away a building is smaller than a pixel, so it is a dot.
    id: "building-dots",
    type: "circle",
    source: "assets",
    maxzoom: 12,
    filter: is("building") as never,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 1.5, 12, 3],
      "circle-color": ["case", possible, WHITE, SIGNAL] as never,
      "circle-stroke-color": INK,
      "circle-stroke-width": 1.25,
    },
  },
  {
    id: "building-glow",
    type: "symbol",
    source: "assets",
    minzoom: 12,
    filter: ["all", is("building"), ["!", possible]] as never,
    layout: { ...symbol, "icon-image": "glow", "icon-size": growing(2) },
    paint: { "icon-opacity": 0.55, "icon-opacity-transition": { duration: 650 } },
  },
  {
    id: "buildings",
    type: "fill",
    source: "assets",
    minzoom: 15,
    filter: is("building") as never,
    paint: { "fill-color": ["case", possible, WHITE, SIGNAL] as never, "fill-opacity": 0.85 },
  },
  {
    id: "building-edges",
    type: "line",
    source: "assets",
    minzoom: 15,
    filter: is("building") as never,
    paint: { "line-color": INK, "line-width": 1.5 },
  },
  {
    id: "building-marks",
    type: "symbol",
    source: "assets",
    minzoom: 12,
    filter: is("building") as never,
    layout: {
      ...symbol,
      "icon-image": ["case", possible, "possible", "likely"] as never,
      "icon-size": growing(1),
      "symbol-sort-key": ["case", possible, 0, 1] as never, // the likely ones on top
    },
  },
];

/** Buildings and roads that a click can find. */
export const ASSET_LAYERS = [
  "building-dots",
  "building-marks",
  "buildings",
  "roads-likely",
  "roads-possible",
];

const api = () => new URL(API_URL, window.location.href);

/** The token goes to our own API only, never to the server of the basemap. */
export function requestFor(url: string): RequestParameters | Promise<RequestParameters> {
  const asked = new URL(url, window.location.href);
  const { origin, pathname } = api();
  const ours = asked.origin === origin && asked.pathname.startsWith(`${pathname}/`);
  return ours ? authHeaders().then((headers) => ({ url, headers })) : { url };
}

function remove(map: MapLibre, id: string): void {
  if (map.getLayer(id)) map.removeLayer(id);
  if (map.getSource(id)) map.removeSource(id);
}

/** Show one result under the place names, in place of the one before. */
export function showPicture(map: MapLibre, picture: Picture | null): void {
  remove(map, PICTURE);
  if (!picture) return;
  const { layer, bounds } = picture;
  map.addSource(PICTURE, {
    type: "raster",
    // The path has {z} in it, which URL would escape.
    tiles: [api().origin + layer.tiles],
    tileSize: 256,
    bounds,
    minzoom: layer.minzoom,
    maxzoom: layer.maxzoom,
  });
  const below = map.getLayer(HEAT) ? HEAT : "names";
  map.addLayer(
    {
      id: PICTURE,
      type: "raster",
      source: PICTURE,
      // Classes have hard edges. A photo is smooth.
      paint: { "raster-resampling": layer.legend.length ? "nearest" : "linear" },
    },
    below,
  );
}

/** Lay the picture of an explanation on its square. */
export function showHeat(map: MapLibre, heat: Explanation | null): void {
  remove(map, HEAT);
  if (!heat) return;
  map.addSource(HEAT, { type: "image", url: heat.image, coordinates: cornersOf(heat.outline) });
  map.addLayer({ id: HEAT, type: "raster", source: HEAT }, "names");
}

type Corner = [number, number];

/** Top left, top right, bottom right, bottom left, whichever corner the ring starts with. */
export function cornersOf(outline: Corners): [Corner, Corner, Corner, Corner] {
  const ring = outline.slice(0, 4);
  const pick = (score: (corner: Corner) => number) =>
    ring.reduce((best, corner) => (score(corner) > score(best) ? corner : best));
  return [
    pick(([lon, lat]) => lat - lon),
    pick(([lon, lat]) => lat + lon),
    pick(([lon, lat]) => lon - lat),
    pick(([lon, lat]) => -lon - lat),
  ];
}

export interface Square extends Pick<TileStatus, "tile_id" | "outline"> {
  /** "part" has some summers but not all, and "plain" shows only the edge. */
  status: TileStatus["status"] | "part" | "plain";
  selected?: boolean;
}

export function showSquares(map: MapLibre, squares: Square[]): void {
  const features = squares.map(
    ({ tile_id, outline, status, selected }): Feature<Polygon> => ({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: [outline] },
      properties: { id: tile_id, status, selected: selected ?? false },
    }),
  );
  void map.getSource<GeoJSONSource>("squares")?.setData({ type: "FeatureCollection", features });
}

/** Let the squares that are worked on breathe, until the returned function is called. */
export function breathe(map: MapLibre): () => void {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return () => undefined;
  let dim = false;
  const beat = window.setInterval(() => {
    dim = !dim;
    map.setPaintProperty(WORKED_ON, "fill-opacity", dim ? DIM : BRIGHT);
  }, BREATH_MS);
  return () => {
    window.clearInterval(beat);
  };
}

export function showAssets(map: MapLibre, assets: AssetShapes | null): void {
  void map.getSource<GeoJSONSource>("assets")?.setData({
    type: "FeatureCollection",
    features: (assets?.features ?? []).map(({ geometry, properties }) => ({
      type: "Feature",
      geometry,
      properties: { kind: properties.asset_type, severity: properties.severity_class },
    })),
  });
}

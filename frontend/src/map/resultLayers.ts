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
import { FIREWEED, INK, LICHEN, WHITE } from "./colours";

/** A layer of a finished job. */
export interface Picture {
  layer: ResultLayer;
  /** West, south, east, north. Nothing is asked outside it. */
  bounds: [number, number, number, number];
}

const NOTHING = { type: "FeatureCollection" as const, features: [] };
const PICTURE = "picture";
const HEAT = "heat";
const LOW = 2; // the class of "possibly affected"

export const SQUARES = "squares";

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
        "done",
        LICHEN,
        "running",
        FIREWEED,
        "failed",
        INK,
        WHITE,
      ],
      "fill-opacity": [
        "match",
        ["get", "status"],
        "done",
        0.75,
        "running",
        0.55,
        "failed",
        0.55,
        "waiting",
        0.45,
        0, // only the edge, but it still reacts to a click
      ],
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

export const assetLayers: LayerSpecification[] = [
  {
    id: "road-edges",
    type: "line",
    source: "assets",
    filter: is("road") as never,
    paint: { "line-color": WHITE, "line-width": 5 },
  },
  {
    id: "roads-likely",
    type: "line",
    source: "assets",
    filter: ["all", is("road"), ["!", possible]] as never,
    paint: { "line-color": INK, "line-width": 2.5 },
  },
  {
    id: "roads-possible",
    type: "line",
    source: "assets",
    filter: ["all", is("road"), possible] as never,
    paint: { "line-color": INK, "line-width": 2, "line-dasharray": [1.5, 1.5] },
  },
  {
    // From far away a building is smaller than a pixel, so it is a dot.
    id: "building-dots",
    type: "circle",
    source: "assets",
    maxzoom: 15,
    filter: is("building") as never,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 1.5, 14, 3],
      "circle-color": ["case", possible, WHITE, INK] as never,
      "circle-stroke-color": ["case", possible, INK, WHITE] as never,
      "circle-stroke-width": 1,
    },
  },
  {
    id: "buildings",
    type: "fill",
    source: "assets",
    minzoom: 15,
    filter: is("building") as never,
    paint: { "fill-color": ["case", possible, WHITE, INK] as never },
  },
  {
    id: "building-edges",
    type: "line",
    source: "assets",
    minzoom: 15,
    filter: is("building") as never,
    paint: { "line-color": ["case", possible, INK, WHITE] as never, "line-width": 1.5 },
  },
];

const api = () => new URL(API_URL, window.location.href);

/** The token goes to our own API only, never to the server of the basemap. */
export function requestFor(url: string): RequestParameters {
  const asked = new URL(url, window.location.href);
  const { origin, pathname } = api();
  const ours = asked.origin === origin && asked.pathname.startsWith(`${pathname}/`);
  return ours ? { url, headers: authHeaders() } : { url };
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
  /** "plain" shows only the edge. */
  status: TileStatus["status"] | "plain";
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

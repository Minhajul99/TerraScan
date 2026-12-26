import type { LineString, Polygon } from "geojson";
import type {
  ExpressionSpecification,
  GeoJSONSource,
  Map as MapLibre,
  StyleSpecification,
} from "maplibre-gl";

import type { Fire, Outline } from "../api/types";
import { basemap } from "./basemap";
import { FIREWEED, INK, LICHEN, WHITE } from "./colours";
import { assetLayers, resultLayers, resultSources } from "./resultLayers";

const NOTHING = { type: "FeatureCollection" as const, features: [] };

/** The layers that react to a click. */
export const FIRE_LAYERS = ["fires", "fire-points"];

/** One value for the fire under the pointer, and another for the rest. */
function hovered(yes: number, no: number): ExpressionSpecification {
  return ["case", ["boolean", ["feature-state", "hover"], false], yes, no];
}

/** The basemap, then the fires of the list, the chosen area and the results. */
export const style: StyleSpecification = {
  ...basemap,
  sources: {
    ...basemap.sources,
    fires: { type: "geojson", data: NOTHING, promoteId: "id" },
    area: { type: "geojson", data: NOTHING },
    sketch: { type: "geojson", data: NOTHING },
    ...resultSources,
  },
  layers: [
    ...basemap.layers,
    ...resultLayers,
    {
      id: "fires",
      type: "fill",
      source: "fires",
      filter: ["==", ["geometry-type"], "Polygon"],
      paint: { "fill-color": FIREWEED, "fill-opacity": hovered(0.6, 0.3) },
    },
    {
      id: "fire-lines",
      type: "line",
      source: "fires",
      filter: ["==", ["geometry-type"], "Polygon"],
      paint: { "line-color": FIREWEED, "line-width": hovered(3.5, 1.5) },
    },
    {
      id: "fire-points",
      type: "circle",
      source: "fires",
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-color": FIREWEED,
        "circle-radius": hovered(9, 5),
        "circle-stroke-color": WHITE,
        "circle-stroke-width": 1.5,
      },
    },
    {
      id: "area-edge",
      type: "line",
      source: "area",
      paint: { "line-color": WHITE, "line-width": 4 },
    },
    { id: "area", type: "line", source: "area", paint: { "line-color": INK, "line-width": 1.75 } },
    ...assetLayers,
    {
      id: "sketch-fill",
      type: "fill",
      source: "sketch",
      filter: ["==", ["geometry-type"], "Polygon"],
      paint: { "fill-color": LICHEN, "fill-opacity": 0.35 },
    },
    {
      id: "sketch-edge",
      type: "line",
      source: "sketch",
      paint: { "line-color": WHITE, "line-width": 6 },
    },
    {
      id: "sketch",
      type: "line",
      source: "sketch",
      paint: { "line-color": INK, "line-width": 3 },
    },
  ],
};

export function showFires(map: MapLibre, fires: Fire[]): void {
  // Only the id goes to the map. Names are shown by React, which escapes them.
  void map.getSource<GeoJSONSource>("fires")?.setData({
    type: "FeatureCollection",
    features: fires.map(({ geometry, properties }) => ({
      type: "Feature",
      geometry,
      properties: { id: properties.id },
    })),
  });
}

export function showArea(map: MapLibre, outline: Outline | null): void {
  void map
    .getSource<GeoJSONSource>("area")
    ?.setData(outline ? { type: "Feature", geometry: outline, properties: {} } : NOTHING);
}

export function hoverFire(map: MapLibre, id: number | null): void {
  map.removeFeatureState({ source: "fires" });
  if (id !== null) map.setFeatureState({ source: "fires", id }, { hover: true });
}

export function showSketch(map: MapLibre, shape: LineString | Polygon | null): void {
  void map
    .getSource<GeoJSONSource>("sketch")
    ?.setData(shape ? { type: "Feature", geometry: shape, properties: {} } : NOTHING);
}

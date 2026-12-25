import type { Geometry } from "geojson";
import type { GeoJSONSource, Map as MapLibre, StyleSpecification } from "maplibre-gl";

import type { Fire, Outline } from "../api/types";
import { basemap } from "./basemap";
import { FIREWEED, INK, WHITE } from "./colours";
import { assetLayers, resultLayers, resultSources } from "./resultLayers";

const NOTHING = { type: "FeatureCollection" as const, features: [] };

/** The layers that react to a click. */
export const FIRE_LAYERS = ["fires", "fire-points"];

/** The basemap, then the fires of the list, the chosen area and the results. */
export const style: StyleSpecification = {
  ...basemap,
  sources: {
    ...basemap.sources,
    fires: { type: "geojson", data: NOTHING },
    area: { type: "geojson", data: NOTHING },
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
      paint: { "fill-color": FIREWEED, "fill-opacity": 0.3 },
    },
    {
      id: "fire-lines",
      type: "line",
      source: "fires",
      filter: ["==", ["geometry-type"], "Polygon"],
      paint: { "line-color": FIREWEED, "line-width": 1.5 },
    },
    {
      id: "fire-points",
      type: "circle",
      source: "fires",
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-color": FIREWEED,
        "circle-radius": 5,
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

/** West, south, east, north. */
export type Bounds = [number, number, number, number];

export function boundsOf(shape: Geometry): Bounds {
  const bounds: Bounds = [Infinity, Infinity, -Infinity, -Infinity];
  function visit(part: unknown): void {
    if (!Array.isArray(part)) return;
    const [lon, lat] = part as unknown[];
    if (typeof lon === "number" && typeof lat === "number") {
      bounds[0] = Math.min(bounds[0], lon);
      bounds[1] = Math.min(bounds[1], lat);
      bounds[2] = Math.max(bounds[2], lon);
      bounds[3] = Math.max(bounds[3], lat);
    } else part.forEach(visit);
  }
  if (shape.type !== "GeometryCollection") visit(shape.coordinates);
  return bounds;
}

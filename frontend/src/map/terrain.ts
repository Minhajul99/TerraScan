import type { Map as MapLibre, RasterDEMSourceSpecification } from "maplibre-gl";

import { PICTURE } from "./resultLayers";

const HEIGHTS = "heights";
const SHADE = "shade"; // MapLibre draws sharper shade from a source of its own
const TILT = 50; // degrees. Place names are part of the images, and get too flat beyond it.

/** The hills of Newfoundland are low, seen from far above. */
export const EXAGGERATION = 2;

// Terrain Tiles of the AWS open data programme: free, without a key (ADR 0030). The address has
// the name of the bucket, so that the security policy allows no other bucket.
const source: RasterDEMSourceSpecification = {
  type: "raster-dem",
  tiles: ["https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png"],
  encoding: "terrarium",
  tileSize: 256,
  maxzoom: 13, // pixels of about 13 m, and the heights of Canada are not finer
  attribution:
    '<a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">Terrain Tiles</a> ' +
    "(Mapzen, with information licensed under the Open Government Licence – Canada)",
};

/** Raise the ground, or lay it flat. The heights are asked for only when they are shown. */
export function showTerrain(map: MapLibre, on: boolean): void {
  if (on) {
    if (!map.getSource(HEIGHTS)) {
      map.addSource(HEIGHTS, source);
      map.addSource(SHADE, source);
      // Under the results, so that their colours stay those of the key.
      map.addLayer(
        { id: SHADE, type: "hillshade", source: SHADE, paint: { "hillshade-exaggeration": 0.6 } },
        map.getLayer(PICTURE) ? PICTURE : "names",
      );
    }
    map.setTerrain({ source: HEIGHTS, exaggeration: EXAGGERATION });
    map.setSky({ "sky-color": "#a9c9dc", "horizon-color": "#e3eaee", "fog-color": "#e3eaee" });
  } else if (map.getSource(HEIGHTS)) {
    map.setTerrain(null);
    map.removeLayer(SHADE);
    map.removeSource(SHADE);
    map.removeSource(HEIGHTS); // and the credit
  }
}

/** Tilt the map to look at the hills, or look straight down with north at the top. */
export function tilt(map: MapLibre, on: boolean): void {
  map.easeTo(on ? { pitch: TILT } : { pitch: 0, bearing: 0 });
}

/** Where a map looks from, for another map that has to show the same. */
export function cameraOf(map: MapLibre) {
  return {
    center: map.getCenter(),
    zoom: map.getZoom(),
    bearing: map.getBearing(),
    pitch: map.getPitch(),
  };
}

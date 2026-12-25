import type { Position } from "geojson";

import type { Outline } from "../api/types";

/** The largest area of a job (spec §10.1). The API checks it exactly. */
export const MAX_AREA_KM2 = 500;

const EARTH_RADIUS_KM = 6371.0088;
const radians = (degrees: number) => (degrees * Math.PI) / 180;

function ringKm2(ring: Position[]): number {
  let sum = 0;
  for (const [i, [lon1 = 0, lat1 = 0]] of ring.entries()) {
    const [lon2 = 0, lat2 = 0] = ring[(i + 1) % ring.length] ?? [];
    sum += radians(lon2 - lon1) * (2 + Math.sin(radians(lat1)) + Math.sin(radians(lat2)));
  }
  return Math.abs((sum * EARTH_RADIUS_KM ** 2) / 2);
}

/** The area on a sphere, within 1% of the exact one. */
export function areaKm2(shape: Outline): number {
  const polygons = shape.type === "Polygon" ? [shape.coordinates] : shape.coordinates;
  return polygons
    .map(([outer = [], ...holes]) =>
      holes.reduce((left, hole) => left - ringKm2(hole), ringKm2(outer)),
    )
    .reduce((sum, km2) => sum + km2, 0);
}

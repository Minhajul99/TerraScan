import type { Position } from "geojson";

import type { Outline } from "../api/types";
import { boundsOf } from "../map/bounds";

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

/** Our size is up to 1% off, so close to the limit the API decides. */
export function isTooLarge(shape: Outline): boolean {
  return areaKm2(shape) > MAX_AREA_KM2 * 1.01;
}

/** Along the surface of the earth. */
export function distanceKm([lon1 = 0, lat1 = 0]: Position, [lon2 = 0, lat2 = 0]: Position): number {
  const across = Math.sin(radians(lon2 - lon1) / 2) ** 2;
  const up = Math.sin(radians(lat2 - lat1) / 2) ** 2;
  const part = up + Math.cos(radians(lat1)) * Math.cos(radians(lat2)) * across;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(part));
}

export interface Measures {
  km2: number;
  /** From west to east, and from south to north. */
  widthKm: number;
  heightKm: number;
  /** The length of all edges. */
  edgeKm: number;
  /** The middle of the box around it. */
  centre: { lon: number; lat: number };
}

export function measuresOf(shape: Outline): Measures {
  const [west, south, east, north] = boundsOf(shape);
  const lat = (south + north) / 2;
  const rings = shape.type === "Polygon" ? shape.coordinates : shape.coordinates.flat();
  return {
    km2: areaKm2(shape),
    widthKm: distanceKm([west, lat], [east, lat]),
    heightKm: distanceKm([west, south], [west, north]),
    edgeKm: rings
      .flatMap((ring) => ring.slice(1).map((to, i) => distanceKm(ring[i] ?? to, to)))
      .reduce((sum, km) => sum + km, 0),
    centre: { lon: (west + east) / 2, lat },
  };
}

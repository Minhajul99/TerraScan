import type { Geometry } from "geojson";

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

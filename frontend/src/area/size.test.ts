import type { Polygon } from "geojson";

import { areaKm2 } from "./size";

const box = (w: number, s: number, e: number, n: number) => [
  [w, s],
  [e, s],
  [e, n],
  [w, n],
  [w, s],
];

test("is close to the area on the ellipsoid that the API uses", () => {
  // pyproj.Geod(ellps="WGS84") gives 83.32 km² for this box near Kingston.
  const shape: Polygon = { type: "Polygon", coordinates: [box(-53.2, 47.7, -53.1, 47.8)] };
  expect(areaKm2(shape)).toBeGreaterThan(83.32 * 0.99);
  expect(areaKm2(shape)).toBeLessThan(83.32 * 1.01);
});

test("does not depend on the drawing direction, and leaves holes out", () => {
  const outer = box(-53.2, 47.7, -53.1, 47.8);
  const plain = areaKm2({ type: "Polygon", coordinates: [outer] });
  expect(areaKm2({ type: "Polygon", coordinates: [[...outer].reverse()] })).toBeCloseTo(plain);
  const hole = box(-53.2, 47.7, -53.15, 47.8);
  expect(areaKm2({ type: "Polygon", coordinates: [outer, hole] })).toBeCloseTo(plain / 2, 1);
  expect(areaKm2({ type: "MultiPolygon", coordinates: [[outer], [outer]] })).toBeCloseTo(plain * 2);
});

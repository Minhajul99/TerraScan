import type { Polygon } from "geojson";

import { areaKm2, measuresOf } from "./size";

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

test("measures the sides, the edge and the middle", () => {
  // pyproj.Geod gives 7.50 km across the middle of this box and 11.12 km for its west side.
  const found = measuresOf({ type: "Polygon", coordinates: [box(-53.2, 47.7, -53.1, 47.8)] });
  expect(found.widthKm).toBeCloseTo(7.5, 1);
  expect(found.heightKm).toBeCloseTo(11.1, 1);
  expect(found.edgeKm).toBeCloseTo(2 * (found.widthKm + found.heightKm), 1);
  expect(found.centre.lon).toBeCloseTo(-53.15);
  expect(found.centre.lat).toBeCloseTo(47.75);
});

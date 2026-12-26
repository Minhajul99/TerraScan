import { tileAt } from "./classAt";

test("finds the tile of a place, and the place in the tile", () => {
  expect(tileAt(0, 0, 1)).toEqual({ x: 1, y: 1, right: 0, below: 0 });
  // From pyproj, EPSG:4326 to EPSG:3857, divided by the size of a tile.
  const { x, y, right, below } = tileAt(-53.1, 47.83, 14);
  expect([x, y]).toEqual([5775, 5706]);
  expect(right).toBeGreaterThanOrEqual(0);
  expect(below).toBeLessThan(1);
});

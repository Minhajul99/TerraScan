import { cellsOf } from "./cells";

const areas = (found: Record<number, number>) =>
  Object.entries(found).map(([value, area_km2]) => ({
    severity_class: Number(value),
    label: "",
    area_km2,
    uncertain_km2: 0,
  }));
const count = (cells: number[]) =>
  Object.fromEntries([...new Set(cells)].map((v) => [v, cells.filter((c) => c === v).length]));

test("divides the cells like the burned ground, the worst first", () => {
  const cells = cellsOf(areas({ 1: 500, 2: 5, 3: 2.5, 4: 2.5 }), 40);
  expect(count(cells)).toEqual({ 2: 20, 3: 10, 4: 10 });
  expect([cells[0], cells[39]]).toEqual([4, 2]);
});

test.each([
  [{ 2: 1, 3: 1, 4: 1 }],
  [{ 2: 1000, 3: 0.01, 4: 0.01, 5: 0.01 }],
  [{ 4: 1 }],
])("always fills all cells, and shows every class: %j", (found) => {
  const cells = cellsOf(areas(found), 40);
  expect(cells).toHaveLength(40);
  expect(new Set(cells).size).toBe(Object.keys(found).length);
});

test("has no cells when nothing burned", () => {
  expect(cellsOf(areas({ 1: 5 }), 40)).toEqual([]);
});

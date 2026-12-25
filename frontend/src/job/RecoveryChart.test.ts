import { marks } from "./RecoveryChart";

test("the axis has round marks around all values, with the level of the forest", () => {
  expect(marks([])).toEqual([0, 0.5, 1, 1.5]);
  expect(marks([-0.33, 0.44])).toEqual([-0.5, 0, 0.5, 1, 1.5]);
  expect(marks([1.7])).toEqual([0, 0.5, 1, 1.5, 2]);
});

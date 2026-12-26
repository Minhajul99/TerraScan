import type { Position } from "geojson";

import {
  addCorner,
  canFinish,
  crosses,
  finish,
  moveCorner,
  newSketch,
  nextStep,
  outlineOf,
  type Sketch,
  undo,
} from "./sketch";

const draw = (sketch: Sketch, ...corners: Position[]) => corners.reduce(addCorner, sketch);
const free = (...corners: Position[]) => draw(newSketch("corners"), ...corners);

test("a box needs two opposite corners", () => {
  const one = draw(newSketch("box"), [-53, 47]);
  expect(one.closed).toBe(false);
  expect(outlineOf(one)).toBeNull();
  // It follows the pointer until the second corner is there.
  expect(outlineOf(one, [-52, 48])?.type).toBe("Polygon");
  const box = addCorner(one, [-52, 48]);
  expect(box.closed).toBe(true);
  expect(box.corners).toEqual([
    [-53, 47],
    [-52, 47],
    [-52, 48],
    [-53, 48],
  ]);
});

test("two corners below each other are not a box yet", () => {
  expect(draw(newSketch("box"), [-53, 47], [-53, 48]).corners).toEqual([[-53, 47]]);
});

test.each([0, 1, 2, 3])("a box stays a box when corner %i moves", (index) => {
  const box = moveCorner(draw(newSketch("box"), [-53, 47], [-52, 48]), index, [-50, 45]);
  expect(box.corners[index]).toEqual([-50, 45]);
  const [a, b, c, d] = box.corners;
  expect([a?.[1], b?.[0], c?.[1], d?.[0]]).toEqual([b?.[1], c?.[0], d?.[1], a?.[0]]);
});

test("a free shape is a line, then a surface, and takes no more corners when it is finished", () => {
  const two = free([-53, 47], [-52, 47]);
  expect(outlineOf(two)?.type).toBe("LineString");
  expect(canFinish(two)).toBe(false);
  expect(finish(two)).toBe(two);
  const three = addCorner(two, [-52, 48]);
  expect(canFinish(three)).toBe(true);
  const done = finish(three);
  expect(canFinish(done)).toBe(false);
  expect(addCorner(done, [-53, 48])).toBe(done);
  expect(outlineOf(done, [0, 0])).toEqual({
    type: "Polygon",
    coordinates: [
      [
        [-53, 47],
        [-52, 47],
        [-52, 48],
        [-53, 47],
      ],
    ],
  });
});

test("undo opens a finished shape, and then takes corners away", () => {
  const done = finish(free([-53, 47], [-52, 47], [-52, 48]));
  expect(undo(done)).toMatchObject({ closed: false, corners: { length: 3 } });
  expect(undo(undo(done)).corners).toHaveLength(2);
  const box = draw(newSketch("box"), [-53, 47], [-52, 48]);
  expect(undo(box)).toEqual({ tool: "box", closed: false, corners: [[-53, 47]] });
  expect(undo(newSketch("box")).corners).toEqual([]);
});

test("finds lines that cross, which the API refuses", () => {
  expect(crosses(free([0, 0], [1, 1], [1, 0], [0, 1]))).toBe(true);
  expect(crosses(free([0, 0], [1, 0], [1, 1], [0, 1]))).toBe(false);
  expect(crosses(free([0, 0], [1, 0], [1, 1]))).toBe(false);
});

test("always says what to do next", () => {
  expect(nextStep(newSketch("box"))).toMatch(/^Click one corner/);
  expect(nextStep(newSketch("box"), true)).toMatch(/^Tap one corner/);
  expect(nextStep(draw(newSketch("box"), [0, 0]))).toMatch(/opposite corner/);
  expect(nextStep(newSketch("corners"))).toMatch(/first corner/);
  expect(nextStep(free([0, 0]))).toMatch(/next corner/);
  expect(nextStep(free([0, 0], [1, 0], [1, 1]))).toMatch(/Finish/);
  expect(nextStep(finish(free([0, 0], [0.1, 0], [0.1, 0.1])))).toMatch(/^Drag a corner/);
  expect(nextStep(finish(free([0, 0], [1, 0], [1, 1])))).toMatch(/^Too large/);
  expect(nextStep(finish(free([0, 0], [1, 1], [1, 0], [0, 1])))).toMatch(/cross/);
});

import type { LineString, Polygon, Position } from "geojson";

import { isTooLarge } from "./size";

/** What the user draws with: a box from two clicks, or a shape with any number of corners. */
export type Tool = "box" | "corners";

export interface Sketch {
  tool: Tool;
  corners: Position[];
  /** Finished. Its corners can still move. */
  closed: boolean;
}

export function newSketch(tool: Tool): Sketch {
  return { tool, corners: [], closed: false };
}

/** Neighbours share a side, so 0 and 1 have the same latitude, 1 and 2 the same longitude. */
function box([lon1 = 0, lat1 = 0]: Position, [lon2 = 0, lat2 = 0]: Position): Position[] {
  return [
    [lon1, lat1],
    [lon2, lat1],
    [lon2, lat2],
    [lon1, lat2],
  ];
}

export function addCorner(sketch: Sketch, at: Position): Sketch {
  if (sketch.closed) return sketch;
  const [first] = sketch.corners;
  if (sketch.tool === "corners" || !first) return { ...sketch, corners: [...sketch.corners, at] };
  if (first[0] === at[0] || first[1] === at[1]) return sketch; // it would have no surface
  return { ...sketch, corners: box(first, at), closed: true };
}

export function canFinish(sketch: Sketch): boolean {
  return sketch.tool === "corners" && !sketch.closed && sketch.corners.length >= 3;
}

export function finish(sketch: Sketch): Sketch {
  return canFinish(sketch) ? { ...sketch, closed: true } : sketch;
}

export function moveCorner(sketch: Sketch, index: number, at: Position): Sketch {
  const { tool, corners } = sketch;
  const opposite = corners[(index + 2) % 4];
  if (tool === "corners" || corners.length < 4 || !opposite) {
    return { ...sketch, corners: corners.map((corner, i) => (i === index ? at : corner)) };
  }
  // Start the new box at the corner that moves, then put it back in its place.
  const [here = at, side = at, , other = at] = box(at, opposite);
  const moved = [...corners];
  moved[index] = here;
  moved[(index + 1) % 4] = index % 2 ? other : side;
  moved[(index + 3) % 4] = index % 2 ? side : other;
  return { ...sketch, corners: moved };
}

export function undo(sketch: Sketch): Sketch {
  const { tool, corners, closed } = sketch;
  if (closed) return { tool, closed: false, corners: tool === "box" ? corners.slice(0, 1) : corners };
  return { ...sketch, corners: corners.slice(0, -1) };
}

/** What to draw. pointer is where the next corner would go. null when it is less than a line. */
export function outlineOf(sketch: Sketch, pointer?: Position | null): LineString | Polygon | null {
  const { tool, corners, closed } = sketch;
  const [first] = corners;
  if (!first) return null;
  let ring = corners;
  if (!closed && pointer) ring = tool === "box" ? box(first, pointer) : [...corners, pointer];
  if (ring.length < 2) return null;
  if (ring.length === 2) return { type: "LineString", coordinates: ring };
  return { type: "Polygon", coordinates: [[...ring, first]] };
}

/** Which side of the line from a to b the point c is on. */
function side([ax = 0, ay = 0]: Position, [bx = 0, by = 0]: Position, [cx = 0, cy = 0]: Position) {
  return Math.sign((bx - ax) * (cy - ay) - (by - ay) * (cx - ax));
}

/** Whether two sides of the shape cross. The API refuses such an area. */
export function crosses({ corners }: Sketch): boolean {
  const sides = corners.map((from, i) => [from, corners[(i + 1) % corners.length] ?? from] as const);
  return sides.some(([a, b], i) =>
    sides.some(([c, d], j) => {
      // Neighbours always meet, in the corner between them.
      if (j < i + 2 || (i === 0 && j === sides.length - 1)) return false;
      return side(a, b, c) !== side(a, b, d) && side(c, d, a) !== side(c, d, b);
    }),
  );
}

/** What to do now, in one or two short sentences. */
export function nextStep(sketch: Sketch, touch = false): string {
  const { tool, corners, closed } = sketch;
  const click = touch ? "Tap" : "Click";
  if (closed) {
    if (crosses(sketch)) return "The lines cross each other. Drag a corner until they do not.";
    const shape = outlineOf(sketch);
    return shape?.type === "Polygon" && isTooLarge(shape)
      ? "Too large. Drag a corner to make it smaller, or zoom in and start again."
      : "Drag a corner to change it, or choose Use this area.";
  }
  if (tool === "box") {
    return corners.length === 0
      ? `${click} one corner of the burned area.`
      : `${click} the opposite corner.`;
  }
  if (corners.length === 0) return `${click} the first corner of the burned area.`;
  if (corners.length < 3) return `${click} the next corner, along the edge of the burned area.`;
  return `${click} more corners, or choose Finish.`;
}

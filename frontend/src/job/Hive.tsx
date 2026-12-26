import type { ClassArea } from "../api/types";
import type { Colours } from "./colours";
import { cellsOf } from "./cells";

const COLUMNS = 20;
const ROWS = 3;
const WIDE = 17.32; // of a cell with a radius of 10
const HIGH = 15;
const CELL = "M0-9 7.8-4.5V4.5L0 9-7.8 4.5V-4.5Z";

/** Cells in the colours of the map. Together they are the ground that burned. */
export function Hive({ classes, colours }: { classes: ClassArea[]; colours: Colours }) {
  const cells = cellsOf(classes, COLUMNS * ROWS);
  return (
    <svg
      className="hive"
      viewBox={`-9 -11 ${String(COLUMNS * WIDE + WIDE / 2 + 1)} ${String(ROWS * HIGH + 7)}`}
      aria-hidden // the sentence next to it says the same
    >
      {cells.map((value, i) => {
        const column = Math.floor(i / ROWS); // fills up from left to right
        const row = i % ROWS;
        const x = column * WIDE + (row % 2 ? WIDE / 2 : 0);
        return (
          <path
            key={i}
            d={CELL}
            transform={`translate(${String(x)} ${String(row * HIGH)})`}
            fill={colours.get(value)}
            style={{ animationDelay: `${String(column * 25)}ms` }}
          />
        );
      })}
    </svg>
  );
}

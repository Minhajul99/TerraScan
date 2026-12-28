import type { Position } from "geojson";

import type { Outline } from "../api/types";
import { boundsOf } from "../map/bounds";

const SIZE = 100;
const MARGIN = 4; // for the line, which is as wide on every size

/** An area as a small drawing, with north at the top. */
export function Shape({ outline }: { outline: Outline }) {
  const [west, south, east, north] = boundsOf(outline);
  const narrow = Math.cos((((south + north) / 2) * Math.PI) / 180); // a degree to the east is shorter
  const scale = SIZE / Math.max((east - west) * narrow, north - south);
  const point = ([lon = 0, lat = 0]: Position) =>
    `${((lon - west) * narrow * scale).toFixed(1)} ${((north - lat) * scale).toFixed(1)}`;
  const polygons = outline.type === "Polygon" ? [outline.coordinates] : outline.coordinates;
  const width = (east - west) * narrow * scale + 2 * MARGIN;
  const height = (north - south) * scale + 2 * MARGIN;
  return (
    <svg
      className="shape"
      data-testid="shape"
      viewBox={`${String(-MARGIN)} ${String(-MARGIN)} ${width.toFixed(1)} ${height.toFixed(1)}`}
      aria-hidden
    >
      <path d={polygons.flat().map((ring) => `M${ring.map(point).join("L")}Z`).join("")} />
    </svg>
  );
}

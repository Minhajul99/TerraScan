import type { ClassArea } from "../api/types";

const ORDER = [4, 3, 2, 5]; // the worst first, and what nobody could see last

/**
 * The severity class of each cell, so that the cells show how the burned ground is divided.
 * A class that is there has at least one cell.
 */
export function cellsOf(classes: ClassArea[], count: number): number[] {
  const burned = ORDER.map((value) => ({
    value,
    area: classes.find((c) => c.severity_class === value)?.area_km2 ?? 0,
  })).filter(({ area }) => area > 0);
  const total = burned.reduce((sum, { area }) => sum + area, 0);
  const shares = burned.map(({ value, area }) => {
    const exact = (area / total) * count;
    return { value, exact, cells: Math.max(1, Math.floor(exact)) };
  });
  // Rounding leaves some cells over, or takes too many. The class that is furthest off changes.
  for (let left = count - shares.reduce((sum, s) => sum + s.cells, 0); left !== 0; ) {
    const step = Math.sign(left);
    const [first] = shares
      .filter(({ cells }) => step > 0 || cells > 1)
      .sort((a, b) => step * (b.exact - b.cells - (a.exact - a.cells)));
    if (!first) break;
    first.cells += step;
    left -= step;
  }
  return shares.flatMap(({ value, cells }) => Array<number>(cells).fill(value));
}

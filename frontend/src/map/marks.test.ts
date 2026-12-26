import type { Map as MapLibre } from "maplibre-gl";

import { glowMark, likelyMark, type Mark, possibleMark, pulse } from "./marks";

const at = ({ data, width }: Mark, x: number, y: number) =>
  [...data.slice((y * width + x) * 4, (y * width + x) * 4 + 4)];
const NEON = [228, 255, 60, 255];

test("a likely affected building has a bright core and bright corners", () => {
  const mark = likelyMark();
  expect(at(mark, 24, 24)).toEqual(NEON);
  expect(at(mark, 24, 24 - 19)).toEqual(NEON); // the corner at the top
  expect(at(mark, 24 + 17, 24)[3]).toBe(0); // open in the middle of a side
  expect(at(mark, 0, 0)[3]).toBe(0);
});

test("a possibly affected building is smaller and hollow", () => {
  const mark = possibleMark();
  expect(at(mark, 24, 24)[3]).toBe(0);
  expect(at(mark, 24, 24 - 19)[3]).toBe(0);
  expect(at(mark, 24 + 7, 24)).toEqual([255, 255, 255, 255]);
});

test("the glow fades out before the edge", () => {
  const mark = glowMark();
  expect(at(mark, 24, 24)[3]).toBeGreaterThan(150);
  expect(at(mark, 0, 24)[3]).toBeLessThan(5);
});

describe("the glow", () => {
  const setPaintProperty = jest.fn();
  const map = { setPaintProperty } as unknown as MapLibre;
  const motion = (reduce: boolean) =>
    jest.spyOn(window, "matchMedia").mockReturnValue({ matches: reduce } as MediaQueryList);

  beforeEach(() => {
    jest.useFakeTimers();
    setPaintProperty.mockClear();
  });
  afterEach(() => {
    jest.useRealTimers();
    jest.restoreAllMocks();
  });

  test("breathes a few times and then stays still", () => {
    motion(false);
    pulse(map);
    jest.advanceTimersByTime(60_000);
    expect(setPaintProperty).toHaveBeenCalledTimes(6);
    expect(setPaintProperty).toHaveBeenLastCalledWith("building-glow", "icon-opacity", 0.55);
  });

  test("stops when the map goes away", () => {
    motion(false);
    pulse(map)();
    jest.advanceTimersByTime(60_000);
    expect(setPaintProperty).not.toHaveBeenCalled();
  });

  test("does not move for people who do not want that", () => {
    motion(true);
    pulse(map);
    jest.advanceTimersByTime(60_000);
    expect(setPaintProperty).not.toHaveBeenCalled();
  });
});

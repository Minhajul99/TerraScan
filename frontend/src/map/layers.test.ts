import type { Map as MapLibre } from "maplibre-gl";

import type { Fire } from "../api/types";
import { boundsOf } from "./bounds";
import { hoverFire, showFires } from "./layers";

test("finds the bounds of any shape", () => {
  expect(boundsOf({ type: "Point", coordinates: [-53, 47] })).toEqual([-53, 47, -53, 47]);
  const ring = [
    [-53, 47],
    [-52, 48],
    [-54, 49, 12],
    [-53, 47],
  ];
  const far = ring.map(([lon = 0, lat = 0]) => [lon - 10, lat + 1]);
  expect(boundsOf({ type: "MultiPolygon", coordinates: [[ring], [far]] })).toEqual([
    -64, 47, -52, 50,
  ]);
});

test("gives the map no text of other sources", () => {
  const setData = jest.fn();
  const map = { getSource: () => ({ setData }) } as unknown as MapLibre;
  const fire = {
    type: "Feature",
    geometry: { type: "Point", coordinates: [-53, 47] },
    properties: { id: 7, name: "<img src=x onerror=alert(1)>" },
  } as unknown as Fire;
  showFires(map, [fire]);
  expect(setData).toHaveBeenCalledWith({
    type: "FeatureCollection",
    features: [{ type: "Feature", geometry: fire.geometry, properties: { id: 7 } }],
  });
});

test("lights up one fire at a time", () => {
  const map = { setFeatureState: jest.fn(), removeFeatureState: jest.fn() };
  hoverFire(map as unknown as MapLibre, 7);
  expect(map.removeFeatureState).toHaveBeenCalledWith({ source: "fires" });
  expect(map.setFeatureState).toHaveBeenCalledWith({ source: "fires", id: 7 }, { hover: true });
  hoverFire(map as unknown as MapLibre, null);
  expect(map.setFeatureState).toHaveBeenCalledTimes(1);
});

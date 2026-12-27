import type { Map as MapLibre } from "maplibre-gl";

import { setTokenSource } from "../api/token";
import type { Explanation, ResultLayer } from "../api/types";
import { breathe, cornersOf, requestFor, showHeat, showPicture } from "./resultLayers";

afterEach(() => {
  setTokenSource(null);
});

test("sends the token to our own API only", async () => {
  setTokenSource(() => Promise.resolve("secret"));
  const ours = "http://api.test/api/v1/jobs/1/layers/best/tiles/9/1/2";
  expect(await requestFor(ours)).toEqual({ url: ours, headers: { Authorization: "Bearer secret" } });
  for (const url of [
    "https://maps-cartes.services.geo.ca/server2_serveur2/tile/1/2/3",
    "https://tiles.maps.eox.at/wmts/1.0.0/1/2/3.jpg",
    "http://api.test.evil.example/api/v1/jobs",
    "http://api.test/api/v10/jobs",
    "https://api.test/api/v1/jobs",
    "http://api.test/elsewhere",
  ]) {
    expect(requestFor(url)).toEqual({ url });
  }
});

function fakeMap() {
  const layers = new Set(["names"]);
  const map = {
    getLayer: (id: string) => layers.has(id),
    getSource: (id: string) => layers.has(id),
    removeLayer: jest.fn((id: string) => layers.delete(id)),
    removeSource: jest.fn(),
    addSource: jest.fn(),
    addLayer: jest.fn(({ id }: { id: string }) => layers.add(id)),
  };
  return { ...map, map: map as unknown as MapLibre };
}

const layer: ResultLayer = {
  name: "best",
  title: "Best available",
  tiles: "/api/v1/jobs/1/layers/best/tiles/{z}/{x}/{y}",
  minzoom: 5,
  maxzoom: 18,
  legend: [],
};

test("asks the API for the tiles of a result, within its bounds", () => {
  const { map, addSource, addLayer, removeLayer } = fakeMap();
  showPicture(map, { layer, bounds: [-53.2, 47.7, -53, 47.9] });
  expect(addSource).toHaveBeenCalledWith(
    "picture",
    expect.objectContaining({
      tiles: ["http://api.test/api/v1/jobs/1/layers/best/tiles/{z}/{x}/{y}"],
      bounds: [-53.2, 47.7, -53, 47.9],
    }),
  );
  expect(addLayer).toHaveBeenCalledWith(expect.anything(), "names");
  showPicture(map, null);
  expect(removeLayer).toHaveBeenCalledWith("picture");
});

test("lays an explanation on its square the right way up", () => {
  // As the API sends it: from the bottom right corner, against the clock. The square leans a bit.
  const outline: Explanation["outline"] = [
    [-53.0, 47.7],
    [-53.01, 47.72],
    [-53.04, 47.71],
    [-53.03, 47.69],
    [-53.0, 47.7],
  ];
  const corners = [outline[2], outline[1], outline[0], outline[3]];
  expect(cornersOf(outline)).toEqual(corners);
  const { map, addSource } = fakeMap();
  showHeat(map, { tile_id: "a", class_id: 4, label: "High", image: "data:image/png;base64,AA", outline });
  expect(addSource).toHaveBeenCalledWith("heat", {
    type: "image",
    url: "data:image/png;base64,AA",
    coordinates: corners,
  });
});

test("the squares that are worked on breathe until they are finished", () => {
  jest.useFakeTimers();
  const still = (matches: boolean) => {
    window.matchMedia = jest.fn(() => ({ matches }) as MediaQueryList);
  };
  const setPaintProperty = jest.fn();
  const map = { setPaintProperty } as unknown as MapLibre;
  still(false);
  const stop = breathe(map);
  jest.advanceTimersByTime(2500);
  expect(setPaintProperty.mock.calls.map((call: unknown[]) => call[2])).toEqual([0.4, 0.85]);
  stop();
  still(true);
  breathe(map);
  jest.advanceTimersByTime(5000);
  expect(setPaintProperty).toHaveBeenCalledTimes(2);
  jest.useRealTimers();
});

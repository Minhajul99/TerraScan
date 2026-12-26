import { act, fireEvent, render, screen } from "@testing-library/react";
import { Map as MapLibre } from "maplibre-gl";

import { BeforeMap } from "./BeforeMap";

test("follows the main map, and the slider moves with the keyboard", () => {
  const side = { once: jest.fn(), jumpTo: jest.fn(), remove: jest.fn() };
  jest.mocked(MapLibre).mockImplementation(() => side as unknown as MapLibre);
  let moved: () => void = jest.fn();
  const unsubscribe = jest.fn();
  const main = {
    getCenter: () => [-53, 47],
    getZoom: () => 11,
    getBearing: () => 0,
    getPitch: () => 60,
    getCenterElevation: () => 120,
    on: (_: string, handler: () => void) => {
      moved = handler;
      return { unsubscribe };
    },
  } as unknown as MapLibre;
  const picture = {
    layer: { name: "before", title: "", tiles: "/x", minzoom: 5, maxzoom: 18, legend: [] },
    bounds: [-54, 47, -53, 48] as [number, number, number, number],
  };
  const { unmount } = render(
    <BeforeMap main={main} picture={picture} outline={null} background="plain" raised />,
  );
  act(moved);
  expect(side.jumpTo).toHaveBeenCalledWith({
    center: [-53, 47],
    zoom: 11,
    bearing: 0,
    pitch: 60,
    elevation: 120,
  });

  const slider = screen.getByRole("slider", { name: /photo before the fire/ });
  expect(slider).toHaveValue("50");
  fireEvent.change(slider, { target: { value: "20" } });
  expect(slider).toHaveValue("20");
  expect(MapLibre).toHaveBeenCalledTimes(1); // moving the slider does not load the map again

  unmount();
  expect(unsubscribe).toHaveBeenCalled();
  expect(side.remove).toHaveBeenCalled();
});

import { act, fireEvent, render, screen } from "@testing-library/react";
import type { Polygon } from "geojson";
import { GPUInitializationError, Map as MapLibre, type StyleSpecification } from "maplibre-gl";

import { startDrawing } from "./draw";
import { MapView, type MapViewProps } from "./MapView";

jest.mock("./draw");

const FakeMap = jest.mocked(MapLibre);
const drawing = jest.mocked(startDrawing);
const triangle: Polygon = {
  type: "Polygon",
  coordinates: [
    [
      [-53.2, 47.7],
      [-53.1, 47.7],
      [-53.1, 47.8],
      [-53.2, 47.7],
    ],
  ],
};

function propsWith(more: Partial<MapViewProps> = {}): MapViewProps {
  return {
    fires: [],
    outline: null,
    focus: null,
    drawing: false,
    onView: jest.fn(),
    onPick: jest.fn(),
    onSketch: jest.fn(),
    onDrawn: jest.fn(),
    ...more,
  };
}

type Handler = (event?: unknown) => void;

function mapThatWorks() {
  const handlers: Record<string, Handler> = {};
  const setData = { setData: jest.fn() };
  const sources: Record<string, unknown> = {
    fires: setData,
    area: setData,
    squares: setData,
    assets: setData,
  };
  const map = {
    addControl: jest.fn(),
    remove: jest.fn(),
    fitBounds: jest.fn(),
    setLayoutProperty: jest.fn(),
    getContainer: () => FakeMap.mock.lastCall?.[0].container,
    getCanvas: () => document.createElement("canvas"),
    getSource: jest.fn((id: string) => sources[id]),
    getLayer: jest.fn((id: string) => (id === "names" ? {} : undefined)),
    addSource: jest.fn(),
    addLayer: jest.fn(),
    getBounds: () => ({
      getWest: () => -200.5,
      getSouth: () => 46.12345,
      getEast: () => -52,
      getNorth: () => 61,
    }),
    once: (name: string, handler: Handler) => {
      handlers[name] = handler;
    },
    on: (name: string, ...rest: unknown[]) => {
      handlers[rest[0] === "squares" ? `${name} squares` : name] = rest.at(-1) as Handler;
      return { unsubscribe: jest.fn() };
    },
  };
  FakeMap.mockImplementation(() => map as unknown as MapLibre);
  const fire = (name: string, event?: unknown) => {
    act(() => handlers[name]?.(event));
  };
  return { map, fire };
}

test("draws the map in its own element and cleans it up", () => {
  const { map, fire } = mapThatWorks();
  const { unmount } = render(<MapView {...propsWith()} />);
  fire("load");

  expect(FakeMap).toHaveBeenCalledTimes(1);
  expect(FakeMap.mock.calls[0]?.[0].container).toBe(document.querySelector(".map"));
  expect(map.remove).not.toHaveBeenCalled();

  unmount();
  expect(map.remove).toHaveBeenCalledTimes(1);
});

test("closes the credit on a small map once the map moves", () => {
  const { fire } = mapThatWorks();
  render(<MapView {...propsWith()} />);
  const credit = document.createElement("details");
  credit.className = "maplibregl-ctrl-attrib maplibregl-compact maplibregl-compact-show";
  document.querySelector(".map")?.append(credit);

  fire("movestart");

  expect(credit).toHaveClass("maplibregl-compact");
  expect(credit).not.toHaveClass("maplibregl-compact-show");
});

test("tells which part of the world it shows, in values that the API accepts", () => {
  const { fire } = mapThatWorks();
  const props = propsWith();
  render(<MapView {...props} />);
  expect(props.onView).not.toHaveBeenCalled();
  fire("load");
  expect(props.onView).toHaveBeenLastCalledWith([-180, 46.123, -52, 61]);
  fire("moveend");
  expect(props.onView).toHaveBeenCalledTimes(2);
});

test("passes on a click on a fire", () => {
  const { fire } = mapThatWorks();
  const props = propsWith();
  render(<MapView {...props} />);
  fire("load");
  fire("click", { features: [{ properties: { id: 5 } }, { properties: { id: 9 } }] });
  expect(props.onPick).toHaveBeenCalledWith(5);
});

test("passes on a click on a square", () => {
  const { fire } = mapThatWorks();
  const onSquare = jest.fn();
  render(<MapView {...propsWith({ onSquare })} />);
  fire("load");
  fire("click squares", { features: [{ properties: { id: "32622-0012-0207" } }] });
  expect(onSquare).toHaveBeenCalledWith("32622-0012-0207");
});

test("the next map starts where the last one was", () => {
  const { fire } = mapThatWorks();
  const { unmount } = render(<MapView {...propsWith()} />);
  fire("load");
  unmount();
  render(<MapView {...propsWith()} />);
  expect(FakeMap.mock.lastCall?.[0].bounds).toEqual([-180, 46.123, -52, 61]);
});

test("changes the background, and the next map keeps it", () => {
  const { map, fire } = mapThatWorks();
  const { unmount } = render(<MapView {...propsWith()} />);
  fire("load");
  const choice = screen.getByRole("combobox", { name: "Background" });
  expect(choice).toHaveValue("plain");

  fireEvent.change(choice, { target: { value: "satellite" } });
  expect(map.setLayoutProperty).toHaveBeenLastCalledWith("satellite", "visibility", "visible");

  unmount();
  render(<MapView {...propsWith()} />);
  fire("load");
  expect(screen.getByRole("combobox", { name: "Background" })).toHaveValue("satellite");
  const style = FakeMap.mock.lastCall?.[0].style as StyleSpecification;
  expect(style.layers.find(({ id }) => id === "land")?.layout?.visibility).toBe("none");
});

test("opens the credit of a new background on a small map", () => {
  const { fire } = mapThatWorks();
  render(<MapView {...propsWith()} />);
  fire("load");
  const credit = document.createElement("details");
  credit.className = "maplibregl-ctrl-attrib maplibregl-compact";
  document.querySelector(".map")?.append(credit);
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "street" } });
  expect(credit).toHaveClass("maplibregl-compact-show");
});

test("zooms to the chosen area once", () => {
  const { map, fire } = mapThatWorks();
  const props = propsWith({ focus: triangle });
  const { rerender } = render(<MapView {...props} />);
  fire("load");
  rerender(<MapView {...props} fires={[]} />);
  expect(map.fitBounds).toHaveBeenCalledTimes(1);
  expect(map.fitBounds).toHaveBeenCalledWith([-53.2, 47.7, -53.1, 47.8], expect.anything());
});

test("draws only while it is asked to, and tells the size", () => {
  const stop = jest.fn();
  drawing.mockReturnValue(stop);
  const { fire } = mapThatWorks();
  const props = propsWith();
  const { rerender } = render(<MapView {...props} />);
  fire("load");
  expect(drawing).not.toHaveBeenCalled();

  rerender(<MapView {...props} drawing />);
  const listeners = drawing.mock.calls[0]?.[1];
  listeners?.onSketch(null);
  expect(props.onSketch).toHaveBeenLastCalledWith(null);
  listeners?.onSketch(triangle);
  expect(props.onSketch).toHaveBeenLastCalledWith(expect.closeTo(41.6, 0));
  listeners?.onDrawn(triangle);
  expect(props.onDrawn).toHaveBeenCalledWith(triangle);

  rerender(<MapView {...props} />);
  expect(stop).toHaveBeenCalledTimes(1);
});

test("says what to do when the browser cannot draw the map", () => {
  FakeMap.mockImplementation(() => {
    throw new (GPUInitializationError as unknown as new () => Error)();
  });
  render(<MapView {...propsWith()} />);
  expect(screen.getByRole("alert")).toHaveTextContent(/turn on hardware acceleration/i);
});

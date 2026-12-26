import { act, fireEvent, render, screen } from "@testing-library/react";
import type { Polygon } from "geojson";
import {
  GPUInitializationError,
  Map as MapLibre,
  Marker,
  type Marker as MapMarker,
  Popup,
  type StyleSpecification,
} from "maplibre-gl";

import type { Fire } from "../api/types";
import { addCorner, newSketch, type Sketch } from "../area/sketch";
import { MapView, type MapViewProps, type Place } from "./MapView";

const FakeMap = jest.mocked(MapLibre);

class Dot {
  constructor(
    readonly x: number,
    readonly y: number,
  ) {}
  dist(other: Dot) {
    return Math.hypot(this.x - other.x, this.y - other.y);
  }
}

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
    onView: jest.fn(),
    onPick: jest.fn(),
    onSketch: jest.fn(),
    onPointer: jest.fn(),
    onHover: jest.fn(),
    ...more,
  };
}

type Handler = (event?: unknown) => void;

function mapThatWorks() {
  const handlers: Record<string, Handler[]> = {};
  const setData = { setData: jest.fn() };
  const sources: Record<string, unknown> = {
    fires: setData,
    area: setData,
    squares: setData,
    assets: setData,
    sketch: setData,
  };
  const map = {
    addControl: jest.fn(),
    remove: jest.fn(),
    fitBounds: jest.fn(),
    setLayoutProperty: jest.fn(),
    setPaintProperty: jest.fn(),
    addImage: jest.fn(),
    getContainer: () => FakeMap.mock.lastCall?.[0].container,
    getCanvas: () => document.createElement("canvas"),
    doubleClickZoom: { enable: jest.fn(), disable: jest.fn() },
    setFeatureState: jest.fn(),
    easeTo: jest.fn(),
    removeFeatureState: jest.fn(),
    queryRenderedFeatures: jest.fn((): unknown[] => []),
    project: ([lng, lat]: [number, number]) => new Dot(lng * 100, lat * 100),
    getSource: jest.fn((id: string) => sources[id]),
    getLayer: jest.fn((id: string) => (id === "names" ? {} : undefined)),
    addSource: jest.fn(),
    addLayer: jest.fn(),
    removeSource: jest.fn(),
    removeLayer: jest.fn(),
    setTerrain: jest.fn(),
    setSky: jest.fn(),
    getCenter: () => ({ lng: -53, lat: 47 }),
    getZoom: () => 9,
    getBearing: () => 0,
    getPitch: jest.fn(() => 0),
    getBounds: () => ({
      getWest: () => -200.5,
      getSouth: () => 46.12345,
      getEast: () => -52,
      getNorth: () => 61,
    }),
    once: (name: string, handler: Handler) => {
      (handlers[name] ??= []).push(handler);
    },
    on: (name: string, ...rest: unknown[]) => {
      // A listener for the fires belongs to two layers, the first is "fires".
      const [layer] = [rest[0]].flat();
      const key = typeof layer === "string" ? `${name} ${layer}` : name;
      const handler = rest.at(-1) as Handler;
      (handlers[key] ??= []).push(handler);
      return {
        unsubscribe: () => {
          handlers[key] = handlers[key]?.filter((one) => one !== handler) ?? [];
        },
      };
    },
  };
  FakeMap.mockImplementation(() => map as unknown as MapLibre);
  const fire = (name: string, event?: unknown) => {
    act(() => {
      for (const handler of handlers[name] ?? []) handler(event);
    });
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
  fire("click fires", { features: [{ properties: { id: 5 } }, { properties: { id: 9 } }] });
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
  expect(FakeMap.mock.lastCall?.[0]).toMatchObject({ center: { lng: -53, lat: 47 }, zoom: 9 });
});

test("changes the background, and the next map keeps it", () => {
  const { map, fire } = mapThatWorks();
  const { unmount } = render(<MapView {...propsWith()} />);
  fire("load");
  const choice = screen.getByRole("combobox", { name: "Background" });
  expect(choice).toHaveValue("street");

  fireEvent.change(choice, { target: { value: "satellite" } });
  expect(map.setLayoutProperty).toHaveBeenLastCalledWith("satellite", "visibility", "visible");

  unmount();
  render(<MapView {...propsWith()} />);
  fire("load");
  expect(screen.getByRole("combobox", { name: "Background" })).toHaveValue("satellite");
  const style = FakeMap.mock.lastCall?.[0].style as StyleSpecification;
  expect(style.layers.find(({ id }) => id === "land")?.layout?.visibility).toBe("none");
});

test("shows the hills in 3D, and asks for them only then", () => {
  const { map, fire } = mapThatWorks();
  const { unmount } = render(<MapView {...propsWith()} />);
  fire("load");
  const button = screen.getByRole("button", { name: "3D" });
  expect(button).toHaveAttribute("aria-pressed", "false");
  expect(map.addSource).not.toHaveBeenCalled();

  fireEvent.click(button);
  expect(button).toHaveAttribute("aria-pressed", "true");
  expect(map.addSource).toHaveBeenCalledWith("heights", expect.anything());
  expect(map.setTerrain).toHaveBeenLastCalledWith({ source: "heights", exaggeration: 2 });
  expect(map.addLayer).toHaveBeenCalledWith(
    expect.objectContaining({ type: "hillshade" }),
    "names", // under the names and the results
  );
  expect(map.easeTo).toHaveBeenLastCalledWith({ pitch: 50 });

  // The next map keeps it.
  unmount();
  map.setTerrain.mockClear();
  render(<MapView {...propsWith()} />);
  fire("load");
  expect(map.setTerrain).toHaveBeenCalled();

  // The hills stay until the map is flat again.
  map.getSource.mockReturnValue({ setData: jest.fn() });
  fireEvent.click(screen.getByRole("button", { name: "3D" }));
  expect(map.easeTo).toHaveBeenLastCalledWith({ pitch: 0, bearing: 0 });
  expect(map.setTerrain).not.toHaveBeenLastCalledWith(null);
  fire("pitchend");
  expect(map.setTerrain).toHaveBeenLastCalledWith(null);
  expect(screen.getByRole("button", { name: "3D" })).toHaveAttribute("aria-pressed", "false");
});

test("tilting the map by hand shows the hills too", () => {
  const { map, fire } = mapThatWorks();
  render(<MapView {...propsWith()} />);
  fire("load");
  map.getPitch.mockReturnValue(35);
  fire("pitchend");
  expect(map.setTerrain).toHaveBeenCalledTimes(1);
  expect(map.easeTo).not.toHaveBeenCalled(); // the user chose the angle
  map.getPitch.mockReturnValue(0);
  fire("pitchend");
  expect(screen.getByRole("button", { name: "3D" })).toHaveAttribute("aria-pressed", "false");
});

test("opens the credit of a new background on a small map", () => {
  const { fire } = mapThatWorks();
  render(<MapView {...propsWith()} />);
  fire("load");
  const credit = document.createElement("details");
  credit.className = "maplibregl-ctrl-attrib maplibregl-compact";
  document.querySelector(".map")?.append(credit);
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "plain" } });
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

type Shown = MapMarker & { at: number[]; fire: (name: string) => void };
const handles = () => (Marker as unknown as { all: Shown[] }).all;
/** A click on this place. The fake map has 100 px per degree. */
const click = (lng: number, lat: number) => ({
  lngLat: { lng, lat },
  point: new Dot(lng * 100, lat * 100),
});

function drawn(sketch: Sketch | null) {
  const made = mapThatWorks();
  const props = propsWith({ sketch });
  const { rerender } = render(<MapView {...props} />);
  made.fire("load");
  return {
    ...made,
    props,
    show: (next: Sketch | null) => {
      rerender(<MapView {...props} sketch={next} />);
    },
  };
}

test("a click adds a corner, and one on the first corner finishes the shape", () => {
  const { map, fire, props, show } = drawn(newSketch("corners"));
  expect(map.doubleClickZoom.disable).toHaveBeenCalled();
  fire("click", click(-53, 47));
  expect(props.onSketch).toHaveBeenLastCalledWith({
    tool: "corners",
    corners: [[-53, 47]],
    closed: false,
  });
  const corners = [
    [-53, 47],
    [-52, 47],
    [-52, 48],
  ];
  show({ tool: "corners", corners, closed: false });
  expect(handles().map(({ at }) => at)).toEqual(corners);
  expect(handles()[0]?.getElement()).toHaveClass("ends");

  jest.mocked(props.onSketch)?.mockClear();
  fire("click", click(-52.01, 48)); // the second click of a double click
  expect(props.onSketch).not.toHaveBeenCalled();
  fire("click", click(-53.05, 47.05));
  expect(props.onSketch).toHaveBeenLastCalledWith({ tool: "corners", corners, closed: true });
  fire("dblclick");
  expect(props.onSketch).toHaveBeenLastCalledWith({ tool: "corners", corners, closed: true });

  show(null);
  expect(handles()).toEqual([]);
  expect(map.doubleClickZoom.enable).toHaveBeenCalled();
});

test("a corner can be dragged, and the others stay", () => {
  const box = addCorner(addCorner(newSketch("corners"), [-53, 47]), [-52, 48]);
  const { props } = drawn(box);
  const [, second] = handles();
  second?.setLngLat([-51, 49]);
  act(() => {
    second?.fire("drag");
  });
  expect(props.onSketch).toHaveBeenLastCalledWith({
    tool: "corners",
    corners: [
      [-53, 47],
      [-51, 49],
    ],
    closed: false,
  });
});

test("tells where the pointer is while the shape is open", () => {
  const { fire, props } = drawn(newSketch("box"));
  fire("mousemove", click(-53, 47));
  expect(props.onPointer).toHaveBeenLastCalledWith([-53, 47]);
  fire("mouseout");
  expect(props.onPointer).toHaveBeenLastCalledWith(null);
});

test("shows the name of the fire under the mouse", () => {
  const { map, fire } = mapThatWorks();
  const kingston = {
    type: "Feature",
    geometry: triangle,
    properties: { id: 5, name: "Kingston", start_date: "2025-08-03", year: 2025, area_ha: 9542 },
  } as Fire;
  const props = propsWith({ fires: [kingston] });
  const { rerender } = render(<MapView {...props} />);
  fire("load");
  fire("mousemove fires", { features: [{ properties: { id: 5 } }], point: { x: 10, y: 20 } });
  expect(props.onHover).toHaveBeenLastCalledWith(5);
  rerender(<MapView {...props} hovered={5} />);
  expect(screen.getByText("Kingston")).toBeVisible();
  expect(screen.getByText("Aug 3, 2025, 9,542 ha")).toBeVisible();
  expect(map.setFeatureState).toHaveBeenCalledWith({ source: "fires", id: 5 }, { hover: true });
  fire("mouseleave fires");
  expect(props.onHover).toHaveBeenLastCalledWith(null);
  expect(screen.queryByText("Kingston")).not.toBeInTheDocument();
});

test("describes the place that the user clicks, until the note is closed", () => {
  const { map, fire } = mapThatWorks();
  map.queryRenderedFeatures.mockReturnValue([{ properties: { kind: "road", severity: 4 } }]);
  const describe = jest.fn<string, [Place]>(() => "a road");
  const props = propsWith();
  const { rerender } = render(<MapView {...props} />);
  fire("load");
  fire("click", click(-53, 47));
  expect(screen.queryByText("a road")).not.toBeInTheDocument();
  rerender(<MapView {...props} describe={describe} />);
  fire("click", click(-53, 47));
  expect(screen.getByText("a road")).toBeVisible();
  expect(describe).toHaveBeenLastCalledWith({
    lng: -53,
    lat: 47,
    asset: { kind: "road", severity: 4 },
  });
  act(() => (Popup as unknown as { all: Shown[] }).all[0]?.fire("close"));
  expect(screen.queryByText("a road")).not.toBeInTheDocument();
});

test("says what to do when the browser cannot draw the map", () => {
  FakeMap.mockImplementation(() => {
    throw new (GPUInitializationError as unknown as new () => Error)();
  });
  render(<MapView {...propsWith()} />);
  expect(screen.getByRole("alert")).toHaveTextContent(/turn on hardware acceleration/i);
});

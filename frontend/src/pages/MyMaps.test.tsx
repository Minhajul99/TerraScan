import { act, fireEvent, render, screen, within } from "@testing-library/react";

import { ApiError } from "../api/client";
import type { MapSummary } from "../api/types";
import { answer } from "../test/api";
import { MyMaps } from "./MyMaps";

const ID = "3f2b8c1e-0000-4000-8000-00000000abcd";
const KINGSTON: MapSummary = {
  id: ID,
  status: "succeeded",
  fire: { name: "Kingston", source_id: "2025_684" },
  outline: {
    type: "Polygon",
    coordinates: [
      [
        [-53.2, 47.7],
        [-53.1, 47.7],
        [-53.1, 47.8],
        [-53.2, 47.7],
      ],
    ],
  },
  fire_start: "2025-08-03",
  created_at: "2025-12-26T15:00:00Z",
  burned_km2: 84.12,
  tiles_total: 9,
  tiles_done: 9,
  tiles_failed: 0,
};
const list = (...maps: MapSummary[]) => ({
  maps,
  truncated: false,
  disclaimer: "Not a damage assessment.",
});

beforeEach(() => {
  window.history.replaceState(null, "", "/#maps");
});
afterEach(() => {
  jest.useRealTimers();
});

/** Until the next question to the API is answered. */
async function later() {
  await act(() => jest.advanceTimersByTimeAsync(10_000));
  await act(() => jest.advanceTimersByTimeAsync(1));
}

const row = (name: RegExp) => screen.findByRole("link", { name });

test("shows what the user needs to know a map again", async () => {
  answer({ "/jobs": list(KINGSTON) });
  render(<MyMaps />);
  const map = await row(/Kingston/);
  expect(map).toHaveTextContent("Ready");
  expect(map).toHaveTextContent("Fire started Aug 3, 2025");
  expect(map).toHaveTextContent("84.1 km² burned");
  expect(map).toHaveTextContent("Mapped Dec 26, 2025");
  expect(screen.getByText("Not a damage assessment.")).toBeInTheDocument();
});

test("opens a map with its name", async () => {
  answer({ "/jobs": list(KINGSTON) });
  render(<MyMaps />);
  fireEvent.click(await row(/Kingston/));
  expect(window.location.hash).toBe(`#job=${ID}`);
  expect(window.history.state).toEqual({ title: "Kingston" });
});

test("leaves a new tab to the browser", async () => {
  answer({ "/jobs": list(KINGSTON) });
  render(<MyMaps />);
  const map = await row(/Kingston/);
  expect(map).toHaveAttribute("href", `#job=${ID}`);
  fireEvent.click(map, { ctrlKey: true });
  expect(window.location.hash).toBe("#maps");
});

test("names a fire without a name, and an area without a fire", async () => {
  answer({
    "/jobs": list(
      { ...KINGSTON, fire: { name: null, source_id: "2024_512" } },
      { ...KINGSTON, id: ID.replace("abcd", "beef"), fire: null },
    ),
  });
  render(<MyMaps />);
  expect(await row(/Fire 2024_512/)).toBeInTheDocument();
  expect(await row(/Area you drew/)).toBeInTheDocument();
});

const running = { ...KINGSTON, burned_km2: null, tiles_done: 3, tiles_failed: 1 };

test.each([
  [{ status: "queued", tiles_done: 0, tiles_failed: 0 }, "Waiting for a free place"],
  [{ status: "running" }, "4 of 9 squares finished"],
  [{ status: "merging" }, "Almost ready"],
  [{ status: "exposure" }, "Almost ready"],
  [{ status: "partial", burned_km2: 0 }, "Ready, with gaps"],
  [{ status: "cancelled" }, "You stopped it"],
  [{ status: "failed" }, "Did not work"],
])("says how far a map is: %o", async (change, words) => {
  answer({ "/jobs": list({ ...running, ...change }) });
  render(<MyMaps />);
  expect(await row(/Kingston/)).toHaveTextContent(words);
});

test("does not promise a map that is not there", async () => {
  answer({ "/jobs": list({ ...running, status: "cancelled" }) });
  render(<MyMaps />);
  const map = await row(/Kingston/);
  expect(map).toHaveTextContent("Started Dec 26, 2025");
  expect(map).not.toHaveTextContent(/Mapped|burned/);
});

test("follows a map that is in progress, and stops when it is ready", async () => {
  jest.useFakeTimers();
  let now = list({ ...running, status: "running" });
  const calls = answer({ "/jobs": () => now });
  render(<MyMaps />);
  await act(() => jest.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("link", { name: /Kingston/ })).toHaveTextContent("4 of 9");
  now = list(KINGSTON);
  await later();
  expect(screen.getByRole("link", { name: /Kingston/ })).toHaveTextContent("Ready");
  await act(() => jest.advanceTimersByTimeAsync(60_000));
  expect(calls).toHaveLength(2);
});

test("keeps the list when the connection is gone for a moment", async () => {
  jest.useFakeTimers();
  let now: unknown = list({ ...running, status: "running" });
  answer({ "/jobs": () => now });
  render(<MyMaps />);
  await act(() => jest.advanceTimersByTimeAsync(0));
  now = new ApiError("unreachable", "No connection.");
  await later();
  expect(screen.getByRole("alert")).toHaveTextContent("No connection.");
  expect(screen.getByRole("link", { name: /Kingston/ })).toBeInTheDocument();
});

test("helps somebody without maps to make one", async () => {
  answer({ "/jobs": list() });
  render(<MyMaps />);
  expect(await screen.findByText(/You have no maps yet/)).toBeInTheDocument();
  expect(screen.queryByText("Not a damage assessment.")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Choose a fire" }));
  expect(window.location.hash).toBe("");
});

test("says when older maps are left out", async () => {
  answer({ "/jobs": { ...list(KINGSTON), truncated: true } });
  render(<MyMaps />);
  expect(await screen.findByText(/newest/)).toHaveTextContent("Only your newest map is shown.");
});

test("draws the shape of the area, with north up and nothing cut off", async () => {
  answer({ "/jobs": list(KINGSTON) });
  render(<MyMaps />);
  const shape = within(await row(/Kingston/)).getByTestId("shape");
  const [x = 0, y = 0, width = 0, height = 0] = (shape.getAttribute("viewBox") ?? "")
    .split(" ")
    .map(Number);
  const points = [...(shape.querySelector("path")?.getAttribute("d") ?? "").matchAll(/(-?[\d.]+) (-?[\d.]+)/g)];
  expect(points).toHaveLength(4);
  for (const [, px, py] of points) {
    expect(Number(px)).toBeGreaterThanOrEqual(x);
    expect(Number(px)).toBeLessThanOrEqual(x + width);
    expect(Number(py)).toBeGreaterThanOrEqual(y);
    expect(Number(py)).toBeLessThanOrEqual(y + height);
  }
  expect(Number(points[2]?.[2])).toBeLessThan(Number(points[0]?.[2])); // 47.8 is above 47.7
  const margins = 8;
  expect((height - margins) / (width - margins)).toBeCloseTo(1 / Math.cos((47.75 * Math.PI) / 180), 1);
});

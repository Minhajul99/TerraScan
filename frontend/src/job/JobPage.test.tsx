import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import { ApiError } from "../api/client";
import type { Assets, Explanation, Job, LayerList, Recovery, Severity } from "../api/types";
import { classAt } from "../map/classAt";
import type { MapViewProps, Place } from "../map/MapView";
import { answer, Stream } from "../test/api";
import { JobPage } from "./JobPage";

jest.mock("../map/classAt");
let map: MapViewProps;
jest.mock("../map/MapView", () => ({
  MapView: (props: MapViewProps) => {
    map = props;
    return <div>map</div>;
  },
}));

const ID = "3f2b8c1e-0000-4000-8000-00000000abcd";
const outline: [number, number][] = [
  [-53, 47.7],
  [-53, 47.72],
  [-53.03, 47.72],
  [-53.03, 47.7],
  [-53, 47.7],
];
const tile = (tile_id: string, status: Job["tiles"][number]["status"]) => ({
  tile_id,
  year: null,
  status,
  outline,
});
const DISCLAIMER = "Likely affected, from 10 m satellite data. Not a damage assessment.";
const done: Job = {
  id: ID,
  job_type: "severity",
  status: "succeeded",
  geometry: { type: "Polygon", coordinates: [outline] },
  fire_start: "2025-08-03",
  pre: null,
  post: null,
  sensors: ["s1", "s2"],
  season_mismatch: false,
  tiles_total: 2,
  tiles_done: 2,
  tiles_failed: 0,
  tiles: [tile("a", "done"), tile("b", "done")],
  s1_newest: "2025-08-20",
  s2_newest: "2025-08-14",
  sev_model_version: "sev-1",
  sar_model_version: "sar-1",
  pipeline_version: "3",
  message: null,
  disclaimer: DISCLAIMER,
};
const legend = [
  { value: 1, label: "Unburned", colour: "#5b9aa6" },
  { value: 2, label: "Low severity", colour: "#f0c33c" },
  { value: 4, label: "High severity", colour: "#9c1c2e" },
  { value: 5, label: "Burned, severity unknown", colour: "#5b4bb7" },
];
const layer = (name: string, title: string, colours = legend) => ({
  name,
  title,
  tiles: `/api/v1/jobs/${ID}/layers/${name}/tiles/{z}/{x}/{y}`,
  minzoom: 5,
  maxzoom: 18,
  legend: colours,
});
const layers: LayerList = {
  layers: [
    layer("best", "Best available"),
    layer("forest", "Forest only"),
    layer("before", "Photo before the fire", []),
    layer("after", "Photo after the fire", []),
  ],
};
const severity: Severity = {
  classes: [
    { severity_class: 1, label: "Unburned", area_km2: 4, uncertain_km2: 0 },
    { severity_class: 2, label: "Low severity", area_km2: 1.04, uncertain_km2: 0.5 },
    { severity_class: 4, label: "High severity", area_km2: 20, uncertain_km2: 0 },
  ],
  land: [
    {
      land: 10,
      label: "Forest",
      classes: [
        { severity_class: 2, label: "Low severity", area_km2: 4, uncertain_km2: 0 },
        { severity_class: 4, label: "High severity", area_km2: 12, uncertain_km2: 0 },
      ],
    },
    {
      land: 90,
      label: "Wetland",
      classes: [{ severity_class: 4, label: "High severity", area_km2: 3, uncertain_km2: 0 }],
    },
    {
      land: 50,
      label: "Built-up land",
      classes: [{ severity_class: 4, label: "High severity", area_km2: 0.7, uncertain_km2: 0 }],
    },
  ],
  land_is_later: false,
};
const assets: Assets = {
  exposure: "available",
  reason: null,
  buildings: [
    { severity_class: 4, label: "High severity", likelihood: "likely affected", source: "osm", count: 40 },
    { severity_class: 4, label: "High severity", likelihood: "likely affected", source: "msft", count: 163 },
    { severity_class: 2, label: "Low severity", likelihood: "possibly affected", source: "osm", count: 1 },
  ],
  roads: [
    { severity_class: 4, label: "High severity", likelihood: "likely affected", length_km: 12.34 },
  ],
  assets: {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: { type: "Polygon", coordinates: [[[-53, 47.7], [-52.9, 47.7], [-53, 47.8], [-53, 47.7]]] },
        properties: { asset_type: "building", severity_class: 4 },
      },
    ],
  },
  truncated: false,
  osm_date: "2026-12-23",
  msft_date: null,
};
const results = {
  [`/jobs/${ID}/layers`]: layers,
  [`/jobs/${ID}/severity`]: severity,
  [`/jobs/${ID}/assets`]: assets,
};
const events = (...jobs: Job[]) =>
  new Stream(...jobs.map((job) => `event: job\r\ndata: ${JSON.stringify(job)}\r\n\r\n`));

function open(jobs: Job[], more: Record<string, unknown> = {}) {
  const calls = answer({ [`/jobs/${ID}/events`]: events(...jobs), ...results, ...more });
  const onBack = jest.fn();
  render(<JobPage id={ID} title="Kingston" onBack={onBack} />);
  return { calls, onBack };
}

const openTab = async (name: string) => {
  fireEvent.click(await screen.findByRole("tab", { name }));
};

// The page loads the chart when it needs it. The first time can take longer than a test waits.
beforeAll(async () => {
  await import("./RecoveryChart");
}, 30_000);

test("shows how far the job is, on the page and on the map", async () => {
  const running: Job = {
    ...done,
    status: "running",
    tiles_done: 1,
    tiles: [tile("a", "done"), tile("b", "running")],
  };
  // The stream ends without a result, and the job is still running when it is asked.
  open([running], { [`/jobs/${ID}`]: running });
  expect(await screen.findByText("1 of 2 squares is finished")).toBeVisible();
  expect(screen.getByRole("progressbar")).toHaveAttribute("value", "1");
  expect(map.squares).toEqual(running.tiles);
  expect(map.picture).toBeNull();
  expect(screen.queryByRole("tab")).not.toBeInTheDocument();
});

test("stops a running job, and goes on from there", async () => {
  const running: Job = { ...done, status: "running", tiles_done: 1, tiles: [tile("a", "done"), tile("b", "running")] };
  const stopped: Job = { ...running, status: "cancelled", tiles: [tile("a", "done"), tile("b", "waiting")] };
  let now = running;
  const { calls } = open([], {
    [`/jobs/${ID}/events`]: () => events(now),
    [`/jobs/${ID}`]: () => now,
    [`POST /jobs/${ID}/cancel`]: () => (now = stopped),
    "POST /jobs": { ...done, id: "3f2b8c1e-0000-4000-8000-00000000beef" },
  });
  jest.useFakeTimers();
  try {
    const stop = await screen.findByRole("button", { name: "Stop" });
    fireEvent.click(stop);
    expect(await screen.findByRole("button", { name: "Stopping…" })).toBeDisabled();
    await act(() => jest.advanceTimersByTimeAsync(6000));
  } finally {
    jest.useRealTimers();
  }
  expect(await screen.findByText("You stopped this analysis")).toBeVisible();
  expect(screen.getByText(/1 of 2 squares were ready/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /^Stop/ })).not.toBeInTheDocument();
  expect(map.squares).toEqual(stopped.tiles);
  fireEvent.click(screen.getByRole("button", { name: "Go on" }));
  await waitFor(() => {
    expect(window.location.hash).toBe("#job=3f2b8c1e-0000-4000-8000-00000000beef");
  });
  expect(calls.find(({ method, path }) => method === "POST" && path === "/jobs")?.body).toEqual({
    geometry: done.geometry,
    fire_start: "2025-08-03",
    pre: null,
    post: null,
    sensors: ["s1", "s2"],
  });
});

test("shows the area of each class, with the disclaimer and where it comes from", async () => {
  open([done]);
  expect(await screen.findByText("About 21.0 km² burned.")).toBeVisible();
  expect(screen.getByText("Most plants are gone on 95% of the burned ground.")).toBeVisible();
  const row = screen.getByRole("row", { name: /High severity/ });
  expect(row).toHaveTextContent("20.0 km²");
  expect(screen.getByText(/Another 0\.5 km² is uncertain/)).toBeVisible();
  expect(screen.getByText(DISCLAIMER)).toBeVisible();
  expect(screen.getByText("Aug 14, 2025")).toBeVisible();
  expect(screen.getByText("Aug 20, 2025")).toBeVisible();
  expect(screen.getByText("sev-1")).not.toBeVisible();
  fireEvent.click(screen.getByText("Models and version"));
  const origin = within(screen.getByRole("region", { name: "Where this map comes from" }));
  for (const text of ["sev-1", "sar-1", "3"]) expect(origin.getByText(text)).toBeVisible();
  expect(map.picture?.layer.name).toBe("best");
  // The photos cover whole squares, which reach further than the burned area.
  expect(map.picture?.bounds).toEqual([-53.03, 47.7, -53, 47.72]);
  expect(map.squares).toEqual([]);
});

test("tells what burned in the forest, and can show only that", async () => {
  open([done]);
  const card = within(await screen.findByRole("region", { name: "Forest" }));
  expect(card.getByText("16.0 km² of forest burned")).toBeVisible();
  expect(card.getByText("Most plants are gone on 75% of the burned forest.")).toBeVisible();
  fireEvent.click(card.getByText("Other land that burned"));
  expect(card.getByText("Wetland").nextElementSibling).toHaveTextContent("3.0 km²");
  expect(card.queryByText(/from 2021/)).not.toBeInTheDocument();
  const only = card.getByRole("button", { name: "Only forest on the map" });
  fireEvent.click(only);
  expect(map.picture?.layer.name).toBe("forest");
  expect(only).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(only);
  expect(map.picture?.layer.name).toBe("best");
});

test("says when the land map can miss forest that burned", async () => {
  open([done], { [`/jobs/${ID}/severity`]: { ...severity, land_is_later: true } });
  expect(await screen.findByText(/The land map is from 2021/)).toBeVisible();
});

test("a result from before there were kinds of land says so", async () => {
  open([done], {
    [`/jobs/${ID}/severity`]: { ...severity, land: [] },
    [`/jobs/${ID}/layers`]: { layers: [layer("best", "Best available")] },
  });
  expect(await screen.findByText(/does not know the kind of land yet/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /Only forest/ })).not.toBeInTheDocument();
});

test("marks the buildings and roads, and never says that they are gone", async () => {
  open([done]);
  const card = within(await screen.findByRole("region", { name: "Property" }));
  expect(card.getByText("203 buildings and 12.3 km of road")).toBeVisible();
  expect(card.getByText("1 building and 0.0 km of road")).toBeVisible();
  expect(card.getByText("0.7 km² of built-up land burned.")).toBeVisible();
  expect(card.getByText(/Nobody has checked the buildings themselves/)).toBeVisible();
  const key = within(screen.getByRole("region", { name: "Map key" }));
  expect(map.assets).toBe(assets.assets);
  expect(key.getByText("Likely affected building")).toBeVisible();
  fireEvent.click(card.getByRole("button", { name: "Mark them on the map" }));
  expect(map.assets).toBeNull();
  expect(key.queryByText("Likely affected building")).not.toBeInTheDocument();
});

test("outside the region it still tells about built-up land", async () => {
  const outside = { ...assets, exposure: "not_available", reason: "outside_region", buildings: [], roads: [] };
  open([done], { [`/jobs/${ID}/assets`]: outside });
  const card = within(await screen.findByRole("region", { name: "Property" }));
  expect(card.getByText(/only known for Newfoundland and Labrador/)).toBeVisible();
  expect(card.getByText("0.7 km² of built-up land burned.")).toBeVisible();
});

test("switches the layer and compares it with the photo before the fire", async () => {
  open([done]);
  const key = within(await screen.findByRole("region", { name: "Map key" }));
  expect(key.getByText("High severity")).toBeVisible();
  expect(key.getByText("Most plants are gone")).toBeVisible();
  expect(map.before).toBeNull();
  fireEvent.click(key.getByRole("checkbox", { name: /Compare/ }));
  expect(map.before?.layer.name).toBe("before");
  fireEvent.change(key.getByLabelText("Map shows"), { target: { value: "after" } });
  expect(map.picture?.layer.name).toBe("after");
  expect(map.before?.layer.name).toBe("before");
  expect(key.queryByText("High severity")).not.toBeInTheDocument();
  fireEvent.change(key.getByLabelText("Map shows"), { target: { value: "before" } });
  expect(map.before).toBeNull(); // nothing to compare it with
  expect(key.queryByRole("checkbox")).not.toBeInTheDocument();
});

test.each([
  [{ 4: 0.01, 2: 20 }, "Most plants are gone on under 1% of the burned ground."],
  [
    { 4: 5, 5: 15 },
    "Most plants are gone on 25% of the burned ground. On 75% of it, clouds or smoke hid how badly it burned.",
  ],
  [{ 5: 20 }, "Clouds or smoke hid how badly it burned."],
  [{ 1: 9, 2: 20 }, "No place was found where most plants are gone."],
])("says in one sentence how bad it is: %j", async (areas, sentence) => {
  const classes = Object.entries(areas).map(([value, area_km2]) => ({
    severity_class: Number(value),
    label: `Class ${value}`,
    area_km2,
    uncertain_km2: 0,
  }));
  open([done], { [`/jobs/${ID}/severity`]: { ...severity, classes } });
  expect(await screen.findByText(sentence)).toBeVisible();
});

test("says so when nothing burned", async () => {
  const classes = [{ severity_class: 1, label: "Unburned", area_km2: 9, uncertain_km2: 0 }];
  open([done], { [`/jobs/${ID}/severity`]: { ...severity, classes } });
  expect(await screen.findByText("No burned ground was found.")).toBeVisible();
  expect(screen.queryByText(/of the burned ground/)).not.toBeInTheDocument();
});

test("does not give the radar classes the meaning of the severity classes", async () => {
  // In the radar layer, 2 is "Burned" and not "Low severity".
  const radar = [{ value: 2, label: "Burned", colour: "#5b4bb7" }];
  open([done], { [`/jobs/${ID}/layers`]: { layers: [layer("radar", "Radar only", radar)] } });
  const key = within(await screen.findByRole("region", { name: "Map key" }));
  expect(key.getByText("Burned")).toBeVisible();
  expect(key.queryByText(/plants/)).not.toBeInTheDocument();
});

test("shows gaps, and warns about other seasons", async () => {
  const gap = [tile("a", "done"), tile("b", "failed")];
  open([
    { ...done, status: "partial", tiles_done: 1, tiles_failed: 1, tiles: gap, season_mismatch: true },
  ]);
  expect(await screen.findByText(/1 of 2 squares did not work/)).toBeVisible();
  expect(screen.getByText(/different seasons/)).toBeVisible();
  expect(map.squares).toEqual([gap[1]]);
});

test("says that a job failed, or is not there", async () => {
  const { onBack } = open([
    { ...done, status: "failed", message: "The analysis did not succeed. Try again later." },
  ]);
  expect(await screen.findByRole("alert")).toHaveTextContent(/did not succeed/);
  fireEvent.click(screen.getByRole("button", { name: "Choose another fire" }));
  expect(onBack).toHaveBeenCalled();
});

test("a job of somebody else looks as if it did not exist", async () => {
  const missing = new ApiError("not_found", "There is no such job.");
  open([], { [`/jobs/${ID}/events`]: missing, [`/jobs/${ID}`]: missing });
  expect(await screen.findByRole("alert")).toHaveTextContent("There is no such job.");
});

test("lists what is likely affected, and low severity apart", async () => {
  const { calls } = open([done]);
  await openTab("Buildings");
  const likely = await screen.findByRole("region", { name: "Likely affected" });
  expect(likely).toHaveTextContent("203 buildings and 12.3 km of road");
  expect(screen.getByRole("region", { name: "Possibly affected" })).toHaveTextContent(
    "1 building and 0.0 km of road",
  );
  expect(screen.getByText(/OpenStreetMap of Dec 23, 2026/)).toBeVisible();
  expect(screen.getByText(DISCLAIMER)).toBeVisible();
  expect(map.assets).toEqual(assets.assets);
  await openTab("Reasons");
  expect(map.assets).toBeNull(); // the photo has to stay clear there
  await openTab("Buildings");
  expect(calls.filter(({ path }) => path.endsWith("/assets"))).toHaveLength(1);
});

test("does not show unknown buildings as none", async () => {
  open([done], {
    [`/jobs/${ID}/assets`]: { ...assets, exposure: "not_available", reason: "outside_region" },
  });
  await openTab("Buildings");
  const tab = within(screen.getByRole("tabpanel"));
  expect(await tab.findByText(/only known for Newfoundland and Labrador/)).toBeVisible();
  expect(screen.queryByText(/km of road/)).not.toBeInTheDocument();
  expect(screen.queryByText(/0 buildings/)).not.toBeInTheDocument();
});

test("the arrow keys go through the tabs", async () => {
  open([done]);
  const first = await screen.findByRole("tab", { name: "Severity" });
  await screen.findByText(/km² burned/);
  fireEvent.keyDown(first, { key: "ArrowLeft" });
  const last = screen.getByRole("tab", { name: "Reasons" });
  expect(last).toHaveFocus();
  expect(last).toHaveAttribute("aria-selected", "true");
});

const recovery: Recovery = {
  job_id: "3f2b8c1e-0000-4000-8000-00000000beef",
  status: "succeeded",
  years: [2024, 2025],
  series: [2024, 2025].map((year) => ({
    year,
    severity_class: 4,
    label: "High severity",
    ndvi_mean: 0.4,
    nbr_mean: 0.2,
    control_nbr_mean: 0.5,
    recovery_index: year === 2024 ? 0.41 : null,
    valid_fraction: 0.973,
  })),
  maps: [2024, 2025].map((year) => ({ year, tiles: `/api/v1/r/${String(year)}/{z}/{x}/{y}` })),
  legend: [{ value: 1, label: "Hardly any green", colour: "#8a5a44" }],
};

test("starts the recovery and shows it when it is ready", async () => {
  let started = false;
  const { calls } = open([done], {
    [`GET /jobs/${ID}/recovery`]: () =>
      started ? recovery : new ApiError("not_found", "There is no recovery analysis yet."),
    [`POST /jobs/${ID}/recovery`]: () => {
      started = true;
      return { ...done, id: recovery.job_id, status: "queued" };
    },
  });
  await openTab("Recovery");
  fireEvent.click(await screen.findByRole("button", { name: "Map the recovery" }));
  const table = await screen.findByText("Show the numbers");
  fireEvent.click(table);
  expect(screen.getByRole("row", { name: /2024 High severity 0\.41/ })).toHaveTextContent("97%");
  expect(screen.getByRole("row", { name: /2025 High severity no data/ })).toBeInTheDocument();
  expect(screen.getByText("Unburned forest nearby")).toBeInTheDocument();
  expect(calls.find(({ method }) => method === "POST")?.body).toEqual({});
});

test("follows a recovery that is still running, then asks for its numbers", async () => {
  let ready = false;
  open([done], {
    [`/jobs/${ID}/recovery`]: () =>
      ready ? recovery : { ...recovery, status: "running", series: [] },
    [`/jobs/${recovery.job_id}/events`]: () => {
      ready = true;
      return events({ ...done, status: "succeeded" });
    },
  });
  await openTab("Recovery");
  expect(await screen.findByText("Show the numbers")).toBeVisible();
});

test("shows a running recovery on the map, square by square", async () => {
  const summer = (tile_id: string, year: number, status: Job["tiles"][number]["status"]) => ({
    ...tile(tile_id, status),
    year,
  });
  const running: Job = {
    ...done,
    id: recovery.job_id,
    job_type: "recovery",
    status: "running",
    tiles_total: 10,
    tiles_done: 4,
    tiles_failed: 1,
    tiles: [
      summer("a", 2024, "done"),
      summer("a", 2025, "done"),
      summer("b", 2024, "done"),
      summer("b", 2025, "waiting"),
      summer("c", 2024, "running"),
      summer("c", 2025, "waiting"),
      summer("d", 2024, "waiting"),
      summer("d", 2025, "waiting"),
      summer("e", 2024, "failed"),
      summer("e", 2025, "done"),
    ],
  };
  const { calls } = open([done], {
    [`/jobs/${ID}/recovery`]: { ...recovery, status: "running", series: [], maps: [] },
    [`/jobs/${recovery.job_id}/events`]: events(running),
    [`/jobs/${recovery.job_id}`]: running,
    [`POST /jobs/${recovery.job_id}/cancel`]: { ...running, status: "cancelled" },
  });
  await openTab("Recovery");
  expect(await screen.findByText("5 of 10 squares are finished")).toBeVisible();
  expect(map.squares?.map(({ tile_id, status }) => [tile_id, status])).toEqual([
    ["a", "done"],
    ["b", "part"],
    ["c", "running"],
    ["d", "waiting"],
    ["e", "failed"],
  ]);
  // No result lies under them, and none is explained.
  expect([map.picture, map.assets, map.describe]).toEqual([null, null, null]);
  expect(screen.queryByRole("region", { name: "Map key" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  await waitFor(() => {
    expect(calls.at(-1)?.path).toBe(`/jobs/${recovery.job_id}/cancel`);
  });
  await openTab("Severity");
  expect(map.picture?.layer.name).toBe("best");
});

test("shows each summer on the map when the recovery is ready", async () => {
  jest.mocked(classAt).mockImplementation(({ name }) =>
    Promise.resolve(name === "recovery-2024" ? (recovery.legend?.[0] ?? null) : null),
  );
  open([done], { [`/jobs/${ID}/recovery`]: recovery });
  await openTab("Recovery");
  await waitFor(() => {
    expect(map.picture?.layer.name).toBe("recovery-2025");
  });
  expect(map.picture?.layer.tiles).toBe("/api/v1/r/2025/{z}/{x}/{y}");
  fireEvent.click(screen.getByRole("button", { name: "2024" }));
  expect(map.picture?.layer.name).toBe("recovery-2024");
  expect(screen.getByRole("button", { name: "2024" })).toHaveAttribute("aria-pressed", "true");
  const key = within(screen.getByRole("region", { name: "Map key" }));
  expect(key.getByLabelText("Map shows")).toHaveDisplayValue("Recovery 2024");
  expect(key.getByText("Hardly any green")).toBeVisible();
  const { unmount } = render(<>{map.describe?.({ lng: -53.1, lat: 47.8, asset: null })}</>);
  expect((await screen.findByText("Plants")).nextElementSibling).toHaveTextContent("Hardly any green");
  unmount();
  await openTab("Severity");
  expect(map.picture?.layer.name).toBe("best");
});

test("a stopped recovery can go on, and an old one can get its maps", async () => {
  const stopped: Job = { ...done, id: recovery.job_id, status: "cancelled", tiles_total: 4, tiles_done: 3 };
  let now: Recovery = { ...recovery, status: "cancelled", series: [], maps: [] };
  const { calls } = open([done], {
    [`GET /jobs/${ID}/recovery`]: () => now,
    [`POST /jobs/${ID}/recovery`]: () => {
      now = now.status === "cancelled" ? { ...recovery, maps: [] } : recovery;
      return done;
    },
    [`/jobs/${recovery.job_id}/events`]: events(stopped),
  });
  await openTab("Recovery");
  expect(await screen.findByText(/3 of 4 squares were ready/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Go on" }));
  expect(await screen.findByText(/before the recovery could be shown on the map/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Map it again" }));
  expect(await screen.findByRole("button", { name: "2025" })).toBeVisible();
  expect(calls.filter(({ method }) => method === "POST")).toHaveLength(2);
});

test("explains that it is too early for the recovery", async () => {
  open([done], {
    [`GET /jobs/${ID}/recovery`]: new ApiError("not_found", "None."),
    [`POST /jobs/${ID}/recovery`]: new ApiError("no_summer_yet", "There has been no full summer."),
  });
  await openTab("Recovery");
  fireEvent.click(await screen.findByRole("button", { name: "Map the recovery" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("no full summer");
  expect(screen.queryByRole("button", { name: "Map the recovery" })).not.toBeInTheDocument();
});

test("explains a square that is picked on the map", async () => {
  const explanation: Explanation = {
    tile_id: "b",
    class_id: 2,
    label: "Low severity",
    image: "data:image/png;base64,AA",
    outline,
  };
  const { calls } = open([done], { [`/jobs/${ID}/explain`]: explanation });
  act(() => map.onSquare?.("b")); // not in this tab
  await openTab("Reasons");
  const show = screen.getByRole("button", { name: "Show what the model saw" });
  expect(show).toBeDisabled();
  act(() => map.onSquare?.("b"));
  expect(map.squares).toContainEqual(expect.objectContaining({ tile_id: "b", selected: true }));
  await waitFor(() => {
    expect(map.picture?.layer.name).toBe("after");
  });
  const classes = screen.getByLabelText("Class");
  expect(within(classes).queryByText("Burned, severity unknown")).not.toBeInTheDocument();
  fireEvent.change(classes, { target: { value: "2" } });
  fireEvent.click(show);
  expect(await screen.findByText(/The stronger the pink/)).toHaveTextContent("Low severity");
  expect(calls.at(-1)?.body).toEqual({ tile_id: "b", class_id: 2 });
  expect(map.heat).toEqual(explanation);
  await openTab("Severity");
  expect(map.heat).toBeNull();
});

test("a job without optical images has nothing to explain", async () => {
  open([{ ...done, sev_model_version: null, s2_newest: null }]);
  expect(await screen.findByRole("tab", { name: "Recovery" })).toBeVisible();
  expect(screen.queryByRole("tab", { name: "Reasons" })).not.toBeInTheDocument();
  expect(await screen.findByText(/km² burned/)).toBeVisible();
});

test("tells what was found at the place that is clicked", async () => {
  jest.mocked(classAt).mockImplementation(({ name }) =>
    Promise.resolve(name === "best" ? (legend[2] ?? null) : null),
  );
  open([done]);
  await screen.findByText(/km² burned/);
  const note = (asset: Place["asset"]) =>
    render(<>{map.describe?.({ lng: -53.1, lat: 47.8, asset })}</>);
  const { unmount, container } = note({ kind: "building", severity: 4 });
  expect(within(container).getByText("Likely affected building")).toBeVisible();
  const ground = await screen.findByText("Ground");
  expect(ground.nextElementSibling).toHaveTextContent("High severityMost plants are gone");
  expect(screen.getByText("47.8000° N, 53.1000° W")).toBeVisible();
  unmount();
  jest.mocked(classAt).mockResolvedValue(null);
  note({ kind: "road", severity: 2 });
  expect(screen.getByText("Possibly affected road")).toBeVisible();
  expect(await screen.findByText("There is no result here.")).toBeVisible();
  await openTab("Reasons");
  expect(map.describe).toBeNull(); // a click picks a square there
});

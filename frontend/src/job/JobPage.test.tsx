import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import { ApiError } from "../api/client";
import type { Assets, Explanation, Job, LayerList, Recovery, Severity } from "../api/types";
import type { MapViewProps } from "../map/MapView";
import { answer, Stream } from "../test/api";
import { JobPage } from "./JobPage";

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
  assets: { type: "FeatureCollection", features: [] },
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

test("shows how far the job is, on the page and on the map", async () => {
  const running: Job = {
    ...done,
    status: "running",
    tiles_done: 1,
    tiles: [tile("a", "done"), tile("b", "running")],
  };
  // The stream ends without a result, and the job is still running when it is asked.
  open([running], { [`/jobs/${ID}`]: running });
  expect(await screen.findByText("1 of 2 squares are ready.")).toBeVisible();
  expect(screen.getByRole("progressbar")).toHaveAttribute("value", "1");
  expect(map.squares).toEqual(running.tiles);
  expect(map.picture).toBeNull();
  expect(screen.queryByRole("tab")).not.toBeInTheDocument();
});

test("shows the area of each class, with the disclaimer and where it comes from", async () => {
  open([done]);
  expect(await screen.findByText("About 21.0 km² burned.")).toBeVisible();
  const row = screen.getByRole("row", { name: /High severity/ });
  expect(row).toHaveTextContent("20.0 km²");
  expect(screen.getByText(/Another 0\.5 km² is uncertain/)).toBeVisible();
  expect(screen.getByText(DISCLAIMER)).toBeVisible();
  expect(screen.getByText("Aug 14, 2025")).toBeVisible();
  expect(screen.getByText("Aug 20, 2025")).toBeVisible();
  expect(screen.getByText("sev-1")).not.toBeVisible();
  fireEvent.click(screen.getByText("Models and version"));
  for (const text of ["sev-1", "sar-1", "3"]) expect(screen.getByText(text)).toBeVisible();
  expect(map.picture?.layer.name).toBe("best");
  // The photos cover whole squares, which reach further than the burned area.
  expect(map.picture?.bounds).toEqual([-53.03, 47.7, -53, 47.72]);
  expect(map.squares).toEqual([]);
});

test("switches the layer and compares it with the photo before the fire", async () => {
  open([done]);
  const key = within(await screen.findByRole("region", { name: "Map key" }));
  expect(key.getByText("High severity")).toBeVisible();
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
  await openTab("Area");
  expect(map.assets).toBeNull();
  await openTab("Buildings");
  expect(calls.filter(({ path }) => path.endsWith("/assets"))).toHaveLength(1);
});

test("does not show unknown buildings as none", async () => {
  open([done], {
    [`/jobs/${ID}/assets`]: { ...assets, exposure: "not_available", reason: "outside_region" },
  });
  await openTab("Buildings");
  expect(await screen.findByText(/only known for Newfoundland and Labrador/)).toBeVisible();
  expect(screen.queryByText(/0 buildings/)).not.toBeInTheDocument();
});

test("the arrow keys go through the tabs", async () => {
  open([done]);
  const first = await screen.findByRole("tab", { name: "Area" });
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
  await openTab("Area");
  expect(map.heat).toBeNull();
});

test("a job without optical images has nothing to explain", async () => {
  open([{ ...done, sev_model_version: null, s2_newest: null }]);
  expect(await screen.findByRole("tab", { name: "Recovery" })).toBeVisible();
  expect(screen.queryByRole("tab", { name: "Reasons" })).not.toBeInTheDocument();
  expect(await screen.findByText(/km² burned/)).toBeVisible();
});

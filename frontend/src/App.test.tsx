import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { Polygon } from "geojson";

import { ApiError } from "./api/client";
import type { AreaCheck, Fire } from "./api/types";
import { App } from "./App";
import type { MapViewProps } from "./map/MapView";
import { answer } from "./test/api";
import { range } from "./words";

// The map is tested on its own. Here it only passes on what the user does with it.
let map: Required<MapViewProps>;
jest.mock("./map/MapView", () => ({
  MapView: (props: MapViewProps) => {
    map = props as Required<MapViewProps>;
    return <div>map</div>;
  },
}));

const square: Polygon = {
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
const huge: Polygon = {
  type: "Polygon",
  coordinates: [
    [
      [-57, 48],
      [-55, 48],
      [-55, 49],
      [-57, 48],
    ],
  ],
};

function fire(id: number, more: Partial<Fire["properties"]> = {}, geometry: Fire["geometry"] = square): Fire {
  return {
    type: "Feature",
    geometry,
    properties: {
      id,
      source: "nbac",
      source_id: `2025_${String(id)}`,
      name: null,
      year: 2025,
      start_date: "2025-08-03",
      end_date: "2025-08-24",
      dates_disagree: false,
      area_ha: 9542.4,
      prescribed: false,
      has_outline: true,
      ...more,
    },
  };
}

const kingston = fire(684, { name: "Kingston" });
const ragged = fire(
  221,
  { name: "Ragged Harbour", end_date: null, area_ha: 1137, has_outline: false },
  { type: "Point", coordinates: [-54.1, 49.5] },
);
const fires = (features: Fire[], truncated = false) => ({
  type: "FeatureCollection",
  features,
  truncated,
});
// The list has rough outlines. The precise one comes with the fire itself.
const rough: Polygon = { type: "Polygon", coordinates: [square.coordinates[0]?.slice(0, 3) ?? []] };
const listed = { ...kingston, geometry: rough };
const pre = { start: "2025-06-19", end: "2025-08-02" };
const post = { start: "2025-08-24", end: "2025-09-23" };
const checked: AreaCheck = {
  area_km2: 41.66,
  tiles: 14,
  pre,
  post,
  season_mismatch: false,
  pre_previous_year: null,
  warnings: [],
};

beforeEach(() => {
  window.history.replaceState(null, "", "/");
});

function open(answers: Record<string, unknown>) {
  const calls = answer(answers);
  render(<App />);
  act(() => {
    map.onView([-68, 46, -52, 61]);
  });
  return calls;
}

test("shows the name, the map and that this is not an official assessment", () => {
  answer({});
  render(<App />);
  expect(screen.getByRole("heading", { level: 1, name: "TerraScan" })).toBeVisible();
  expect(screen.getByText("map")).toBeVisible();
  expect(screen.getByText(/does not replace an official damage assessment/)).toBeVisible();
});

test("lists the known fires of the map view", async () => {
  const calls = open({ "/fires": fires([kingston, fire(677)]) });
  const item = await screen.findByRole("button", { name: /Kingston/ });
  expect(item).toHaveTextContent("9,542 ha");
  expect(item).toHaveTextContent("Aug 3, 2025");
  expect(screen.getByRole("button", { name: /Fire 2025_677/ })).toBeVisible();
  expect(calls.map((c) => c.path)).toEqual(["/fires?bbox=-68%2C46%2C-52%2C61"]);
  expect(map.fires).toHaveLength(2);
});

test("asks again for another view and for a year", async () => {
  const calls = open({ "/fires": fires([kingston]) });
  await screen.findByRole("button", { name: /Kingston/ });
  act(() => {
    map.onView([-54, 47, -53, 48]);
  });
  fireEvent.change(screen.getByLabelText("Year"), { target: { value: "2022" } });
  await waitFor(() => {
    expect(calls.at(-1)?.path).toBe("/fires?bbox=-54%2C47%2C-53%2C48&year=2022");
  });
});

test("says that the list is cut off, or empty", async () => {
  open({ "/fires": fires([kingston], true) });
  expect(await screen.findByText(/zoom in or choose a year/i)).toBeVisible();
});

test("says what to do when there are no fires", async () => {
  open({ "/fires": fires([]) });
  expect(await screen.findByText(/no known fires in this view/i)).toBeVisible();
});

test("shows an error with a way to try again", async () => {
  open({ "/fires": new ApiError("rate_limit", "Too many requests.") });
  expect(await screen.findByRole("alert")).toHaveTextContent("Too many requests.");
  answer({ "/fires": fires([kingston]) });
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("button", { name: /Kingston/ })).toBeVisible();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("a chosen fire fills in the area and dates, and the API checks them", async () => {
  const calls = open({ "/fires": fires([listed]), "/fires/684": kingston, "/windows/suggest": checked });
  fireEvent.click(await screen.findByRole("button", { name: /Kingston/ }));

  expect(screen.getByRole("heading", { level: 2, name: "Kingston" })).toBeVisible();
  expect(screen.getByLabelText("Fire started")).toHaveValue("2025-08-03");
  expect(screen.getByLabelText("Fire ended")).toHaveValue("2025-08-24");
  expect(await screen.findByText(/41\.7 km²/)).toBeVisible();
  expect(calls.at(-1)).toEqual({
    method: "POST",
    path: "/windows/suggest",
    body: { fire_start: "2025-08-03", fire_end: "2025-08-24", geometry: square },
  });
  expect(map.outline).toEqual(square);
  expect(map.fires).toEqual([]); // their rough outlines would lie under the precise one
});

test("a fire can be picked on the map too, but not in the middle of another step", async () => {
  open({ "/fires": fires([listed, ragged]), "/fires/684": kingston, "/windows/suggest": checked });
  await screen.findByRole("button", { name: /Kingston/ });
  act(() => {
    map.onPick(684);
  });
  expect(screen.getByRole("heading", { level: 2, name: "Kingston" })).toBeVisible();
  act(() => {
    map.onPick(221);
  });
  expect(screen.getByRole("heading", { level: 2, name: "Kingston" })).toBeVisible();
  expect(await screen.findByText(/41\.7 km²/)).toBeVisible();
});

test("shows why the API refuses an area", async () => {
  open({
    "/fires": fires([listed]),
    "/fires/684": kingston,
    "/windows/suggest": new ApiError("outside_region", "The area must be inside Canada."),
  });
  fireEvent.click(await screen.findByRole("button", { name: /Kingston/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The area must be inside Canada.");
});

test("marks fires that are too large for one area", async () => {
  open({ "/fires": fires([fire(1, { area_ha: 50_001 }), fire(2, { area_ha: 50_000 })]) });
  expect(await screen.findByRole("button", { name: /2025_1/ })).toHaveTextContent(/too large/i);
  expect(screen.getByRole("button", { name: /2025_2/ })).not.toHaveTextContent(/too large/i);
});

test("shows sharper outlines when the user zooms in to draw", async () => {
  const calls = open({ "/fires": fires([listed]) });
  fireEvent.click(await screen.findByRole("button", { name: "Draw the area" }));
  act(() => {
    map.onView([-54, 47, -53, 48]);
  });
  await waitFor(() => {
    expect(calls.at(-1)?.path).toBe("/fires?bbox=-54%2C47%2C-53%2C48");
  });
  expect(map.fires).toHaveLength(1);
});

test("moves the keyboard to each new step, but not when the page opens", async () => {
  open({ "/fires": fires([listed]), "/fires/684": kingston, "/windows/suggest": checked });
  const item = await screen.findByRole("button", { name: /Kingston/ });
  expect(document.body).toHaveFocus();
  fireEvent.click(item);
  expect(screen.getByRole("heading", { level: 2, name: "Kingston" })).toHaveFocus();
  expect(await screen.findByText(/41\.7 km²/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Choose another fire" }));
  expect(screen.getByRole("heading", { level: 2, name: "Choose a fire" })).toHaveFocus();
});

test("offers to draw a part of a fire that is too large", async () => {
  open({
    "/fires": fires([listed]),
    "/fires/684": new ApiError("too_large", "This fire is larger than 500 km². Draw the part that you need."),
  });
  fireEvent.click(await screen.findByRole("button", { name: /Kingston/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/larger than 500 km²/);
  fireEvent.click(screen.getByRole("button", { name: "Draw the area" }));
  expect(map.drawing).toBe(true);
  act(() => {
    map.onDrawn(square);
  });
  expect(screen.getByRole("heading", { level: 2, name: "Kingston" })).toBeVisible();
});

test("warns when the sources disagree about the dates", async () => {
  const unsure = fire(1, { dates_disagree: true });
  open({
    "/fires": fires([unsure]),
    "/fires/1": unsure,
    "/windows/suggest": checked,
  });
  fireEvent.click(await screen.findByRole("button", { name: /2025_1/ }));
  expect(screen.getByText(/sources disagree/i)).toBeVisible();
  expect(await screen.findByText(/41\.7 km²/)).toBeVisible();
});

test("a drawn area needs the start date before it is checked", async () => {
  const calls = open({ "/fires": fires([]), "/windows/suggest": checked });
  fireEvent.click(await screen.findByRole("button", { name: "Draw the area" }));
  expect(map.drawing).toBe(true);
  act(() => {
    map.onSketch(120.4);
  });
  expect(screen.getByText(/120 km²/)).toBeVisible();
  act(() => {
    map.onDrawn(square);
  });

  expect(map.drawing).toBe(false);
  expect(screen.getByRole("heading", { level: 2, name: "Your area" })).toBeVisible();
  expect(screen.getByText(/enter the day the fire started/i)).toBeVisible();
  expect(calls.some((c) => c.method === "POST")).toBe(false);

  fireEvent.change(screen.getByLabelText("Fire started"), { target: { value: "2024-07-01" } });
  expect(await screen.findByText(/41\.7 km²/)).toBeVisible();
  expect(calls.at(-1)?.body).toEqual({
    fire_start: "2024-07-01",
    fire_end: null,
    geometry: square,
  });
});

test("says at once that a drawn area is too large, without asking the API", async () => {
  const calls = open({ "/fires": fires([]) });
  fireEvent.click(await screen.findByRole("button", { name: "Draw the area" }));
  act(() => {
    map.onDrawn(huge);
  });
  fireEvent.change(screen.getByLabelText("Fire started"), { target: { value: "2024-07-01" } });
  expect(screen.getByRole("alert")).toHaveTextContent(/at most 500 km²/);
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Draw it again" }));
  expect(map.drawing).toBe(true);
});

test("a fire without an outline has to be drawn, and keeps its name and date", async () => {
  open({ "/fires": fires([ragged]), "/windows/suggest": checked });
  const item = await screen.findByRole("button", { name: /Ragged Harbour/ });
  expect(item).toHaveTextContent(/no outline/);
  fireEvent.click(item);
  expect(map.drawing).toBe(true);
  expect(map.focus).toEqual(ragged.geometry);
  act(() => {
    map.onDrawn(square);
  });
  expect(screen.getByRole("heading", { level: 2, name: "Ragged Harbour" })).toBeVisible();
  expect(screen.getByLabelText("Fire started")).toHaveValue("2025-08-03");
  expect(await screen.findByText(/41\.7 km²/)).toBeVisible();
});

test("the way back stands above the title of a step", async () => {
  open({ "/fires": fires([listed]), "/fires/684": kingston, "/windows/suggest": checked });
  fireEvent.click(await screen.findByRole("button", { name: /Kingston/ }));
  await screen.findByText(/41\.7 km²/);
  const back = screen.getByRole("button", { name: "Choose another fire" });
  const title = screen.getByRole("heading", { level: 2, name: "Kingston" });
  expect(back.compareDocumentPosition(title)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
});

test("goes back to the list", async () => {
  open({ "/fires": fires([listed]), "/fires/684": kingston, "/windows/suggest": checked });
  fireEvent.click(await screen.findByRole("button", { name: /Kingston/ }));
  await screen.findByText(/41\.7 km²/);
  fireEvent.click(screen.getByRole("button", { name: "Choose another fire" }));
  expect(within(screen.getByRole("list")).getByRole("button", { name: /Kingston/ })).toBeVisible();
  expect(map.outline).toBeNull();
});

/** Kingston chosen, with this answer to its dates. */
async function openDates(suggestion: Partial<AreaCheck> = {}) {
  const calls = open({
    "/fires": fires([listed]),
    "/fires/684": kingston,
    "/windows/suggest": { ...checked, ...suggestion },
  });
  fireEvent.click(await screen.findByRole("button", { name: /Kingston/ }));
  await screen.findByText(/41\.7 km²/);
  fireEvent.click(screen.getByText("Change the days"));
  const field = (group: string, name: string) =>
    within(screen.getByRole("group", { name: group })).getByLabelText(name);
  return { calls, field };
}

const BEFORE = "Images before the fire";
const AFTER = "Images after the fire";

test("suggests the days to compare", async () => {
  const { field } = await openDates();
  expect(field(BEFORE, "First day")).toHaveValue(pre.start);
  expect(field(BEFORE, "Last day")).toHaveValue(pre.end);
  expect(field(AFTER, "First day")).toHaveValue(post.start);
  expect(field(AFTER, "Last day")).toHaveValue(post.end);
  expect(screen.queryByRole("button", { name: /suggested days/ })).not.toBeInTheDocument();
});

test("says in short which days it compares, and the fields are folded away", async () => {
  const { field } = await openDates();
  const days = (title: string) => screen.getByText(title, { selector: "dt" }).nextElementSibling;
  expect(days("Before the fire")).toHaveTextContent(range(pre.start, pre.end));
  expect(days("After the fire")).toHaveTextContent(range(post.start, post.end));
  fireEvent.change(field(BEFORE, "First day"), { target: { value: "" } });
  expect(days("Before the fire")).toHaveTextContent("Not filled in");
  expect(field(BEFORE, "First day")).toBeVisible();
  fireEvent.click(screen.getByText("Change the days"));
  expect(screen.getByText("First day", { selector: "fieldset:first-of-type label" })).not.toBeVisible();
});

test("the API checks days that the user changes, and they can go back", async () => {
  const { calls, field } = await openDates();
  fireEvent.change(field(AFTER, "Last day"), { target: { value: "2025-09-10" } });
  expect(field(AFTER, "Last day")).toHaveValue("2025-09-10");
  const mine = { ...post, end: "2025-09-10" };
  await waitFor(() => {
    expect(calls.at(-1)?.body).toMatchObject({ pre, post: mine });
  });
  // The API refuses fields that it does not know, such as the rest of its own answer.
  const sent = Object.keys(calls.at(-1)?.body as object).sort();
  expect(sent).toEqual(["fire_end", "fire_start", "geometry", "post", "pre"]);
  fireEvent.click(screen.getByRole("button", { name: "Use the suggested days" }));
  expect(field(AFTER, "Last day")).toHaveValue(post.end);
});

test("keeps the days on the screen while they are wrong, with the reason", async () => {
  const { field } = await openDates();
  answer({
    "/windows/suggest": new ApiError("bad_window", "The window after the fire must be 5 to 60 days long."),
  });
  fireEvent.change(field(AFTER, "Last day"), { target: { value: "2025-08-25" } });
  expect(await screen.findByRole("alert")).toHaveTextContent(/5 to 60 days long/);
  expect(field(AFTER, "Last day")).toHaveValue("2025-08-25");
  expect(screen.getByRole("button", { name: "Use the suggested days" })).toBeVisible();
});

test("does not ask the API about a day that is not filled in", async () => {
  const { calls, field } = await openDates();
  const before = calls.length;
  fireEvent.change(field(BEFORE, "First day"), { target: { value: "" } });
  expect(await screen.findByText("Fill in all four days.")).toBeVisible();
  expect(calls).toHaveLength(before);
});

test("offers the previous year when the seasons differ", async () => {
  const earlier = { start: "2024-08-24", end: "2024-09-23" };
  const { calls, field } = await openDates({ season_mismatch: true, pre_previous_year: earlier });
  expect(screen.getByText(/different seasons/)).toBeVisible();
  answer({ "/windows/suggest": { ...checked, pre: earlier } });
  fireEvent.click(screen.getByRole("button", { name: "Use Aug 24 to Sep 23, 2024 before the fire" }));
  expect(field(BEFORE, "First day")).toHaveValue(earlier.start);
  expect(field(AFTER, "First day")).toHaveValue(post.start);
  await waitFor(() => {
    expect(screen.queryByText(/different seasons/)).not.toBeInTheDocument();
  });
  expect(calls.length).toBeGreaterThan(0);
});

test("says so when there is no earlier year to use", async () => {
  await openDates({ season_mismatch: true });
  expect(screen.getByText(/different seasons/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /before the fire$/ })).not.toBeInTheDocument();
});

test("warns about winter and about a fire that is too recent", async () => {
  await openDates({ warnings: ["winter", "post_too_short"] });
  expect(screen.getByText(/snow and frozen ground/i)).toBeVisible();
  expect(screen.getByText(/fewer than 5 days/i)).toBeVisible();
});

test("new fire dates bring new suggestions", async () => {
  const { calls, field } = await openDates();
  fireEvent.change(field(AFTER, "Last day"), { target: { value: "2025-09-10" } });
  fireEvent.change(screen.getByLabelText("Fire started"), { target: { value: "2025-08-04" } });
  await waitFor(() => {
    expect(calls.at(-1)?.body).toEqual({
      fire_start: "2025-08-04",
      fire_end: "2025-08-24",
      geometry: square,
    });
  });
});

const ID = "3f2b8c1e-0000-4000-8000-00000000abcd";

test("starts the job with both satellites and goes to it, and Back keeps the days", async () => {
  const { calls, field } = await openDates();
  fireEvent.change(field(AFTER, "Last day"), { target: { value: "2025-09-10" } });
  expect(screen.getByRole("button", { name: "Map the burn" })).toBeDisabled(); // not checked yet
  const missing = new ApiError("not_found", "There is no such job.");
  const later = answer({
    "/windows/suggest": checked,
    "/jobs": { id: ID },
    [`/jobs/${ID}/events`]: missing,
    [`/jobs/${ID}`]: missing,
  });
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Map the burn" })).toBeEnabled();
  });
  fireEvent.click(screen.getByRole("button", { name: "Map the burn" }));
  expect(await screen.findByText("There is no such job.")).toBeVisible();
  expect(screen.getByRole("heading", { level: 2, name: "Kingston" })).toBeVisible();
  expect(later.find(({ path }) => path === "/jobs")?.body).toEqual({
    geometry: square,
    fire_start: "2025-08-03",
    pre,
    post: { ...post, end: "2025-09-10" },
    sensors: ["s2", "s1"],
  });
  expect(calls.some(({ path }) => path === "/jobs")).toBe(false);

  answer({ "/windows/suggest": checked, "/fires/684": kingston, "/fires": fires([listed]) });
  act(() => {
    window.history.back();
  });
  fireEvent.click(await screen.findByText("Change the days"));
  expect(screen.getByRole("group", { name: AFTER })).toBeVisible();
  expect(field(AFTER, "Last day")).toHaveValue("2025-09-10");
});

test("needs at least one satellite, and shows why a job is refused", async () => {
  await openDates();
  fireEvent.click(screen.getByRole("checkbox", { name: /Radar/ }));
  fireEvent.click(screen.getByRole("checkbox", { name: /Optical/ }));
  expect(screen.getByText("Choose at least one satellite.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Map the burn" })).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox", { name: /Radar/ }));
  const calls = answer({ "/jobs": new ApiError("daily_limit", "You have reached the number of jobs per day.") });
  fireEvent.click(screen.getByRole("button", { name: "Map the burn" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/jobs per day/);
  expect(calls[0]?.body).toMatchObject({ sensors: ["s1"] });
});

test("the credits name every licence and say who sees the visitor", () => {
  window.history.replaceState(null, "", "#credits");
  answer({});
  render(<App />);
  const page = screen.getByRole("main");
  for (const text of [
    /OpenStreetMap contributors/,
    /Microsoft building footprints/,
    /Open Database License/,
    /modified Copernicus Sentinel data/,
    /National Burned Area Composite/,
    /WorldCover/,
    /EOX IT Services in Austria\. Their server sees\s+the same, but only while you choose/,
    /CC BY-NC-SA 4\.0/,
    /Natural Resources Canada\. Their server sees your IP\s+address/,
  ]) {
    expect(page).toHaveTextContent(text);
  }
});

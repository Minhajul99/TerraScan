import { expect, type Locator, type Page, test } from "@playwright/test";

// The layout on screens of every size, with made-up answers, so it needs no other service.
const SCREENS = [
  { name: "small phone", width: 320, height: 568 },
  { name: "phone", width: 390, height: 844 },
  { name: "phone on its side", width: 844, height: 390 },
  { name: "small phone on its side", width: 568, height: 320 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "tablet on its side", width: 1024, height: 768 },
  { name: "laptop", width: 1366, height: 768 },
  { name: "large screen", width: 2560, height: 1440 },
];

const ID = "3f2b8c1e-0000-4000-8000-00000000abcd";
const RING = [
  [-53.03, 47.8],
  [-53.03, 47.84],
  [-53.1, 47.84],
  [-53.1, 47.8],
  [-53.03, 47.8],
];
const GEOMETRY = { type: "Polygon", coordinates: [RING] };
const LEGEND = [
  ["Unburned", "#5b9aa6"],
  ["Low severity", "#f0c33c"],
  ["Moderate severity", "#e9762b"],
  ["High severity", "#9c1c2e"],
  ["Burned, severity unknown", "#5b4bb7"],
].map(([label, colour], i) => ({ value: i + 1, label, colour }));
const JOB = {
  id: ID,
  job_type: "severity",
  status: "succeeded",
  geometry: GEOMETRY,
  sensors: ["s1", "s2"],
  season_mismatch: false,
  tiles_total: 1,
  tiles_done: 1,
  tiles_failed: 0,
  tiles: [{ tile_id: "32622-0132-2071", year: null, status: "done", outline: RING }],
  s1_newest: "2025-09-20",
  s2_newest: "2025-09-22",
  sev_model_version: "sev-r34-1.0.0",
  sar_model_version: "sar-r34-1.0.0",
  pipeline_version: "0.2.0",
  message: null,
  disclaimer: "Likely affected, from 10 m satellite data. Not a damage assessment.",
};
// The same area while it is worked on: 6 x 3 squares, in every state.
const RUNNING_ID = "3f2b8c1e-0000-4000-8000-00000000beef";
const STATES = ["done", "done", "done", "done", "running", "running", "waiting", "waiting", "failed"];
const SQUARES = Array.from({ length: 18 }, (_, i) => {
  const [west, south, wide, high] = [-53.17 + (i % 6) * 0.034, 47.71 + Math.floor(i / 6) * 0.023, 0.034, 0.023];
  return {
    tile_id: `square-${String(i)}`,
    year: null,
    status: STATES[(i * 4) % 9],
    outline: [
      [west, south],
      [west + wide, south],
      [west + wide, south + high],
      [west, south + high],
      [west, south],
    ],
  };
});
const RUNNING = {
  ...JOB,
  id: RUNNING_ID,
  status: "running",
  tiles_total: 18,
  tiles_done: 8,
  tiles_failed: 2,
  tiles: SQUARES,
};
const layer = (name: string, title: string, legend = LEGEND) => ({
  name,
  title,
  tiles: `/api/v1/jobs/${ID}/layers/${name}/tiles/{z}/{x}/{y}`,
  minzoom: 5,
  maxzoom: 18,
  legend,
});
const window = { start: "2025-08-25", end: "2025-09-24" };
const affected = (severity_class: number, likelihood: string) => ({
  severity_class,
  label: LEGEND[severity_class - 1]?.label,
  likelihood,
});
const FIRE = {
  type: "Feature",
  geometry: GEOMETRY,
  properties: {
    id: 1,
    source: "nbac",
    source_id: "2025_1",
    name: "Kingston",
    year: 2025,
    start_date: "2025-08-03",
    end_date: "2025-08-25",
    dates_disagree: true,
    area_ha: 9542,
    prescribed: false,
    has_outline: true,
  },
};
// A few houses and a road, some of them on ground with low severity.
const HOUSES = [
  ...Array.from({ length: 12 }, (_, i) => {
    const [x, y] = [-53.085 + (i % 4) * 0.012, 47.735 + Math.floor(i / 4) * 0.012];
    const size = 0.0002;
    return {
      type: "Feature",
      geometry: {
        type: "Polygon",
        coordinates: [[[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]],
      },
      properties: { asset_type: "building", severity_class: i % 3 ? 4 : 2 },
    };
  }),
  {
    type: "Feature",
    geometry: { type: "LineString", coordinates: [[-53.09, 47.73], [-53.06, 47.755], [-53.04, 47.77]] },
    properties: { asset_type: "road", severity_class: 4 },
  },
];
const ANSWERS: Record<string, unknown> = {
  "/fires": {
    type: "FeatureCollection",
    features: Array.from({ length: 40 }, (_, i) => ({
      ...FIRE,
      properties: { ...FIRE.properties, id: i + 1, name: i ? `Fire ${String(i)}` : "Kingston" },
    })),
    truncated: true,
  },
  "/fires/1": FIRE,
  "/windows/suggest": {
    area_km2: 95.7,
    tiles: 30,
    pre: window,
    post: window,
    season_mismatch: true,
    pre_previous_year: window,
    warnings: ["winter"],
  },
  [`/jobs/${ID}/layers`]: {
    layers: [
      layer("best", "Best available"),
      layer("forest", "Forest only"),
      layer("before", "Photo before the fire", []),
      layer("after", "Photo after the fire", []),
    ],
  },
  [`/jobs/${ID}/severity`]: {
    classes: LEGEND.map(({ value, label }) => ({
      severity_class: value,
      label,
      area_km2: value === 2 ? 1234.5 : 10,
      uncertain_km2: 1,
    })),
    land: [
      ["Forest", 10],
      ["Wetland", 90],
      ["Built-up land", 50],
    ].map(([label, land], i) => ({
      land,
      label,
      classes: LEGEND.map(({ value, label }) => ({
        severity_class: value,
        label,
        area_km2: (value * 40) / (1 + 9 * i),
        uncertain_km2: 0,
      })),
    })),
    land_is_later: true,
  },
  [`/jobs/${ID}/assets`]: {
    exposure: "available",
    reason: null,
    buildings: [
      { ...affected(4, "likely affected"), source: "osm", count: 12_345 },
      { ...affected(5, "likely affected"), source: "osm", count: 62 },
      { ...affected(2, "possibly affected"), source: "osm", count: 1311 },
    ],
    roads: [{ ...affected(4, "likely affected"), length_km: 211.2 }],
    assets: { type: "FeatureCollection", features: HOUSES },
    truncated: false,
    osm_date: "2026-12-23",
    msft_date: "2019-05-08",
  },
  [`/jobs/${ID}/recovery`]: {
    job_id: ID,
    status: "succeeded",
    years: [2023, 2024, 2025, 2026],
    series: [2023, 2024, 2025, 2026].flatMap((year) =>
      LEGEND.slice(1).map(({ value, label }) => ({
        year,
        severity_class: value,
        label,
        ndvi_mean: 0.4,
        nbr_mean: 0.2,
        control_nbr_mean: 0.6,
        recovery_index: (year - 2022) / 5 - value / 20,
        valid_fraction: 0.97,
      })),
    ),
    maps: [2023, 2024, 2025, 2026].map((year) => ({
      year,
      tiles: `/api/v1/jobs/${ID}/recovery/${String(year)}/tiles/{z}/{x}/{y}`,
    })),
    legend: [
      ["Hardly any green", "#8a5a44"],
      ["Some green", "#d9b45b"],
      ["Mostly green", "#8fc05a"],
      ["Like the forest nearby", "#1d7d4f"],
    ].map(([label, colour], i) => ({ value: i + 1, label, colour })),
  },
};

/** An area with a ragged edge, like a burn. */
const ragged = (corners: number) => ({
  type: "Polygon",
  coordinates: [
    Array.from({ length: corners + 1 }, (_, i) => {
      const turn = ((i % corners) / corners) * 2 * Math.PI;
      const far = 0.03 + 0.012 * Math.sin(turn * 3) + (i % corners % 2) * 0.004;
      return [-53.1 + 1.6 * far * Math.cos(turn), 47.8 + far * Math.sin(turn)];
    }),
  ],
});
const MAPS = {
  truncated: true,
  disclaimer: JOB.disclaimer,
  maps: [
    { status: "succeeded", fire: { name: "Kingston", source_id: "2025_684" }, burned_km2: 84.1 },
    { status: "running", fire: null },
    { status: "queued", fire: { name: null, source_id: "2024_512" } },
    { status: "partial", fire: { name: "A fire with a long name near Northwest Gander River", source_id: "1" }, burned_km2: 0 },
    { status: "failed", fire: { name: "Paradise Lake", source_id: "2022_260" } },
    { status: "cancelled", fire: null },
  ].map((map, i) => ({
    burned_km2: null,
    ...map,
    id: i === 0 ? ID : ID.replace("abcd", `000${String(i)}`),
    outline: i === 5 ? GEOMETRY : ragged(20 + i * 9),
    fire_start: "2025-08-03",
    created_at: "2025-12-26T15:00:00Z",
    tiles_total: 18,
    tiles_done: 8,
    tiles_failed: 2,
  })),
};

async function standIn(page: Page): Promise<void> {
  await page.route(/maps-cartes\.services\.geo\.ca|tiles\.maps\.eox\.at|amazonaws/, (route) => route.abort());
  await page.route(/\/api\/v1\//, (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    if (path.endsWith("/events")) {
      return route.fulfill({
        contentType: "text/event-stream",
        body: `event: job\ndata: ${JSON.stringify(path.includes(RUNNING_ID) ? RUNNING : JOB)}\n\n`,
      });
    }
    if (path === "/jobs") return route.fulfill({ json: MAPS });
    if (path === `/jobs/${RUNNING_ID}`) return route.fulfill({ json: RUNNING });
    if (/\/(layers\/(best|forest)|recovery\/\d+)\/tiles\//.test(path)) {
      return route.fulfill({ contentType: "image/png", body: RED_TILE });
    }
    const answer = ANSWERS[path];
    return answer ? route.fulfill({ json: answer }) : route.fulfill({ status: 204 });
  });
}

// One pixel in the colour of "High severity", stretched over a whole tile.
const RED_TILE = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGOYI6P3HwAEJAHm/Czz3QAAAABJRU5ErkJggg==",
  "base64",
);

const boxOf = async (part: Locator) => {
  const box = await part.boundingBox();
  if (!box) throw new Error("it is not on the page");
  return box;
};

/** Nothing sticks out at the side, and the map is large enough to use. */
async function fits(page: Page, width: number): Promise<void> {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  const map = await boxOf(page.locator(".frame > .map"));
  // The panel moves under the map on phones. It must not show through while tiles load.
  const ground = await page
    .locator(".frame")
    .evaluate((frame) => getComputedStyle(frame).backgroundColor);
  expect(ground).toMatch(/^rgb\(/);
  expect(map.width).toBeGreaterThanOrEqual(240);
  expect(map.height).toBeGreaterThanOrEqual(200);
  // Text that is cut off at the side, apart from tables and tabs that scroll on their own.
  const cut = await page.evaluate(() =>
    [...document.querySelectorAll(".panel :is(p, h2, h3, button, label, dd, td, .value)")]
      .filter((part) => !part.closest(".wide, .quiet, .tabs"))
      .filter((part) => {
        const { right, width: wide } = part.getBoundingClientRect();
        const panel = document.querySelector(".panel")?.getBoundingClientRect().right ?? 0;
        return wide > 0 && right > panel + 1;
      })
      .map((part) => part.textContent),
  );
  expect(cut).toEqual([]);
}

/** Click on the map, at a part of its width and height. */
async function clickMap(page: Page, across: number, down: number): Promise<void> {
  const map = await boxOf(page.locator(".frame > .map"));
  await page.mouse.click(map.x + map.width * across, map.y + map.height * down);
}

/** They do not cover each other. What is hidden on this screen covers nothing. */
async function apart(first: Locator, second: Locator): Promise<void> {
  if (!(await second.isVisible())) return;
  const [a, b] = [await boxOf(first), await boxOf(second)];
  const across = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
  const down = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
  expect(Math.min(across, down)).toBeLessThanOrEqual(0);
}

for (const { name, width, height } of SCREENS) {
  test.describe(`${name}, ${String(width)} × ${String(height)}`, () => {
    test.use({ viewport: { width, height } });

    test("choosing a fire", async ({ page }, info) => {
      await standIn(page);
      await page.goto("/");
      // Deep in the list, so that the next step has to bring its heading into view.
      await page.getByRole("button", { name: "Fire 30" }).scrollIntoViewIfNeeded();
      await fits(page, width);
      await page.screenshot({ path: info.outputPath("list.png") });
      await page.getByRole("button", { name: "How it works" }).scrollIntoViewIfNeeded();
      await page.getByRole("button", { name: "How it works" }).click();
      const help = page.getByRole("dialog");
      await expect(help.getByRole("button", { name: "Close" })).toBeInViewport({ ratio: 1 });
      expect(await help.evaluate((box) => box.scrollWidth - box.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: info.outputPath("help.png") });
      await help.getByRole("button", { name: "Close" }).click();
      // Next to the map, the list scrolls below the year. Low screens need the room.
      if (width > height && height > 640) {
        await expect(page.getByLabel("Year")).toBeInViewport({ ratio: 1 });
      }
      await page.getByRole("button", { name: /Kingston/ }).click();
      const heading = page.getByRole("heading", { name: "Kingston" });
      await expect(heading).toBeInViewport();
      const top = (await boxOf(heading)).y;
      const map = await boxOf(page.locator(".frame > .map"));
      if (map.width === width) expect(top).toBeGreaterThanOrEqual(map.y + map.height - 1);
      await expect(page.getByRole("button", { name: "Map the burn" })).toBeEnabled();
      // On top of its title, the way back has to be in view as well.
      await expect(page.getByRole("button", { name: "Choose another fire" })).toBeInViewport({ ratio: 1 });
      // Nobody has to scroll to find the button that starts the analysis.
      if (height > 640) {
        await expect(page.getByRole("button", { name: "Map the burn" })).toBeInViewport({ ratio: 1 });
      }
      await fits(page, width);
      await page.screenshot({ path: info.outputPath("fire.png") });
      await page.getByText("Change the days").click();
      await page.getByLabel("Last day").last().scrollIntoViewIfNeeded();
      await fits(page, width);
      await page.screenshot({ path: info.outputPath("days.png") });
      // A trial click fails when something else covers the button.
      await page.getByRole("button", { name: "Map the burn" }).click({ trial: true });
    });

    test("drawing an area", async ({ page }, info) => {
      await standIn(page);
      await page.goto("/");
      await page.getByRole("button", { name: "Draw the area" }).click();
      const bar = page.getByRole("group", { name: "Drawing" });
      const use = page.getByRole("button", { name: "Use this area" });
      const barIsFree = async () => {
        await expect(bar).toBeInViewport({ ratio: 1 });
        await apart(bar, page.locator(".maplibregl-ctrl-top-right .maplibregl-ctrl"));
        await apart(bar, page.locator(".background"));
        await apart(bar, page.locator(".raise"));
        await apart(bar, page.locator(".maplibregl-ctrl-attrib"));
      };
      await expect(bar).toHaveText(/^Click one corner/);
      await barIsFree();
      await fits(page, width);
      await page.screenshot({ path: info.outputPath("start.png") });

      // The map still shows the whole province, so this box is too large.
      await clickMap(page, 0.35, 0.6);
      await expect(bar).toHaveText(/^Click the opposite corner/);
      await barIsFree();
      await clickMap(page, 0.6, 0.8);
      await expect(page.getByRole("alert")).toContainText("at most 500 km²");
      await expect(bar).toHaveText(/^Too large/);
      await expect(use).toBeDisabled();
      await expect(page.locator(".corner")).toHaveCount(4);
      await barIsFree();
      await fits(page, width);
      await page.screenshot({ path: info.outputPath("large.png") });

      await bar.getByRole("button", { name: "Start again" }).click();
      await expect(page.locator(".corner")).toHaveCount(0);
    });

    test("the progress", async ({ page }, info) => {
      await standIn(page);
      await page.goto(`/#job=${RUNNING_ID}`);
      await expect(page.getByText("10 of 18 squares are finished")).toBeVisible();
      const stop = page.getByRole("button", { name: "Stop" });
      await stop.scrollIntoViewIfNeeded();
      await fits(page, width);
      await stop.click({ trial: true });
      await page.waitForTimeout(1500); // the flight to the area
      await page.screenshot({ path: info.outputPath("progress.png") });
    });

    test("the results", async ({ page }, info) => {
      await standIn(page);
      await page.goto(`/#job=${ID}`);
      await expect(page.getByText(/km² burned/)).toBeVisible();
      for (const about of ["About: High severity", "About: Newest image"]) {
        const question = page.getByRole("button", { name: about }).first();
        await question.scrollIntoViewIfNeeded();
        await question.click();
        await expect(page.getByRole("tooltip")).toBeInViewport({ ratio: 1 });
        await apart(page.getByRole("tooltip"), question);
        await page.screenshot({ path: info.outputPath(`${about.slice(7)}.png`) });
      }
      await page.keyboard.press("Escape");
      await expect(page.getByRole("tooltip")).toHaveCount(0);
      await page.screenshot({ path: info.outputPath("area.png") });
      await clickMap(page, 0.5, 0.75);
      const note = page.locator(".maplibregl-popup");
      await expect(note).toContainText("High severity");
      await expect(note).toContainText("Most plants are gone");
      await expect(note).toContainText("° N");
      await page.waitForTimeout(600); // on a small map the place moves down
      await apart(note, page.getByRole("region", { name: "Map key" }));
      await apart(note, page.locator(".background"));
      await apart(note, page.locator(".raise"));
      await page.screenshot({ path: info.outputPath("note.png") });
      await note.getByRole("button").click();
      await expect(note).toHaveCount(0);
      const key = page.getByRole("region", { name: "Map key" });
      const background = page.locator(".background");
      await expect(background).toBeInViewport({ ratio: 1 });
      await apart(background, key);
      await apart(background, page.locator(".maplibregl-ctrl-top-right .maplibregl-ctrl"));
      await apart(background, page.locator(".maplibregl-ctrl-attrib-button"));
      // The satellite images come from another company, so nothing may ask it before the user does.
      const asked: string[] = [];
      page.on("request", (request) => asked.push(new URL(request.url()).host));
      await page.waitForTimeout(500);
      expect(asked).not.toContain("tiles.maps.eox.at");
      expect(asked.filter((host) => host.includes("amazonaws"))).toEqual([]);
      const raise = page.getByRole("button", { name: "3D" });
      await expect(raise).toBeInViewport({ ratio: 1 });
      for (const other of [
        key,
        background,
        page.locator(".maplibregl-ctrl-top-right .maplibregl-ctrl"),
        page.locator(".maplibregl-ctrl-attrib-button"),
      ]) {
        await apart(raise, other);
      }
      const heights = page.waitForRequest(/^https:\/\/elevation-tiles-prod\.s3\.amazonaws\.com\//);
      await raise.click();
      await heights;
      await apart(key, page.locator(".maplibregl-ctrl-attrib"));
      await page.waitForTimeout(700);
      await raise.click();
      await expect(raise).toHaveAttribute("aria-pressed", "false");
      const images = page.waitForRequest(/tiles\.maps\.eox\.at/);
      await page.getByLabel("Background").selectOption("satellite");
      await images;
      // The longer credit of these images is open now.
      await apart(background, page.locator(".maplibregl-ctrl-attrib"));
      await apart(key, page.locator(".maplibregl-ctrl-attrib"));
      const scale = page.locator(".maplibregl-ctrl-scale");
      if (await scale.isVisible()) await apart(scale, page.locator(".maplibregl-ctrl-attrib"));
      await page.getByLabel("Background").selectOption("plain");
      await expect(key.getByRole("combobox")).toBeInViewport({ ratio: 1 });
      await expect(key.getByRole("checkbox")).toBeInViewport({ ratio: 1 });
      await apart(key, page.locator(".maplibregl-ctrl-top-right .maplibregl-ctrl"));
      await apart(key, page.locator(".maplibregl-ctrl-attrib"));
      await key.getByRole("checkbox").check();
      await page.getByRole("slider").press("ArrowRight");
      // The handle is in the middle. Nothing may lie on top of it, or of the name next to it.
      const handle = await boxOf(page.getByRole("slider"));
      const middle = { x: handle.x + handle.width / 2, y: handle.y + handle.height / 2 };
      expect(
        await page.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.tagName, middle),
      ).toBe("INPUT");
      const name = page.locator(".side-name");
      await apart(name, key);
      await apart(name, page.locator(".maplibregl-ctrl-attrib"));
      await page.screenshot({ path: info.outputPath("compare.png") });
      for (const tab of ["Buildings", "Recovery", "Reasons", "Severity"]) {
        await page.getByRole("tab", { name: tab }).click();
        // Less than 1, because it can lie between two pixels.
        await expect(page.getByRole("tab", { name: "Reasons" })).toBeInViewport({ ratio: 0.99 });
        if (width > height && height > 640) {
          await expect(page.getByRole("heading", { name: "Your burn map" })).toBeInViewport({ ratio: 0.99 });
        }
        await expect(page.getByRole("tabpanel")).not.toHaveText(/Loading|Looking|Drawing/);
        await fits(page, width);
        await page.screenshot({ path: info.outputPath(`${tab}.png`) });
      }
    });

    test("my maps", async ({ page }, info) => {
      await standIn(page);
      await page.goto("/#maps");
      const maps = page.getByRole("list", { name: "Maps" }).getByRole("link");
      await expect(maps).toHaveCount(MAPS.maps.length);
      for (const map of await maps.all()) {
        await apart(map.locator(".shape"), map.locator("strong"));
        await apart(map.locator("strong"), map.locator(".state"));
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      await page.screenshot({ path: info.outputPath("maps.png") });
      await maps.first().click();
      await expect(page.getByRole("heading", { name: "Kingston" })).toBeVisible();
      if (width > 640) await page.getByRole("link", { name: "My maps" }).click();
      else await page.goBack();
      await expect(maps.first()).toBeVisible();
    });

    test("the credits", async ({ page }) => {
      await page.goto("/#credits");
      await expect(page.getByRole("heading", { name: "Credits", exact: true })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
    });

    test("the privacy policy, without scripts", async ({ browser }, info) => {
      const plain = await browser.newContext({ javaScriptEnabled: false, viewport: { width, height } });
      const page = await plain.newPage();
      const problems: string[] = [];
      page.on("console", (message) => problems.push(message.text()));
      await page.goto("http://127.0.0.1:5173/privacy");
      await expect(page.getByRole("heading", { name: "Privacy policy" })).toBeVisible();
      const mail = await boxOf(page.getByRole("link", { name: /@/ }).first());
      expect(mail.x + mail.width).toBeLessThanOrEqual(width);
      await page.screenshot({ path: info.outputPath("privacy.png"), fullPage: true });
      expect(problems).toEqual([]);
      await plain.close();
    });
  });
}

test("draws, corrects and uses an area with the mouse", async ({ page }, info) => {
  await standIn(page);
  await page.goto("/");
  // Close to the ground, where an area of a few km² is large enough to click.
  await page.getByRole("button", { name: /Kingston/ }).click();
  await expect(page.getByText("95.7 km²")).toBeVisible();
  await page.waitForTimeout(3000); // the flight to the fire
  await page.getByRole("button", { name: "Choose another fire" }).click();
  await page.getByRole("button", { name: "Draw the area" }).click();

  // A box, then drag one of its corners.
  await clickMap(page, 0.4, 0.4);
  await clickMap(page, 0.6, 0.6);
  const size = page.locator(".area-facts .answer");
  const small = parseFloat(await size.innerText());
  const corner = await boxOf(page.locator(".corner").nth(2));
  await page.mouse.move(corner.x + corner.width / 2, corner.y + corner.height / 2);
  await page.mouse.down();
  await page.mouse.move(corner.x + 120, corner.y + 90, { steps: 5 });
  await page.mouse.up();
  await expect(page.locator(".corner")).toHaveCount(4);
  expect(parseFloat(await size.innerText())).toBeGreaterThan(small * 1.3);
  await page.screenshot({ path: info.outputPath("box.png") });

  // A free shape. A double click adds the last corner and finishes.
  await page.getByText("Free shape").click();
  await expect(page.locator(".corner")).toHaveCount(0);
  await clickMap(page, 0.4, 0.4);
  await clickMap(page, 0.6, 0.45);
  await clickMap(page, 0.65, 0.65);
  const bar = page.getByRole("group", { name: "Drawing" });
  await expect(bar.getByRole("button", { name: "Finish" })).toBeVisible();
  await page.screenshot({ path: info.outputPath("shape.png") });
  const map = await boxOf(page.locator(".frame > .map"));
  await page.mouse.dblclick(map.x + map.width * 0.45, map.y + map.height * 0.7);
  await expect(page.locator(".corner")).toHaveCount(4);
  await expect(bar).toHaveText(/^Drag a corner/);

  await page.getByRole("button", { name: "Use this area" }).click();
  await expect(size).toBeInViewport({ ratio: 1 });
  await page.getByRole("button", { name: /Kingston.*Use the dates/ }).click();
  await expect(page.getByLabel("Fire started")).toHaveValue("2025-08-03");
  await expect(page.getByRole("button", { name: "Map the burn" })).toBeEnabled();
  await page.screenshot({ path: info.outputPath("used.png") });
  await page.getByRole("button", { name: "Change the area" }).click();
  await expect(page.locator(".corner")).toHaveCount(4);
});

test("a fire on the map tells its name", async ({ page }, info) => {
  await standIn(page);
  await page.goto("/");
  await page.getByRole("button", { name: /Kingston/ }).click();
  await expect(page.getByText("95.7 km²")).toBeVisible();
  await page.waitForTimeout(3000);
  await page.getByRole("button", { name: "Choose another fire" }).click();
  const map = await boxOf(page.locator(".frame > .map"));
  await page.mouse.move(map.x + map.width / 2, map.y + map.height / 2, { steps: 5 });
  await expect(page.locator(".tip")).toContainText("9,542 ha");
  await expect(page.locator(".fires .hot")).toHaveCount(1);
  await page.screenshot({ path: info.outputPath("tip.png") });
});

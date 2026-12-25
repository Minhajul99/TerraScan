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
    assets: { type: "FeatureCollection", features: [] },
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
  },
};

async function standIn(page: Page): Promise<void> {
  await page.route(/maps-cartes\.services\.geo\.ca|tiles\.maps\.eox\.at/, (route) => route.abort());
  await page.route(/\/api\/v1\//, (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    if (path.endsWith("/events")) {
      return route.fulfill({
        contentType: "text/event-stream",
        body: `event: job\ndata: ${JSON.stringify(JOB)}\n\n`,
      });
    }
    const answer = ANSWERS[path];
    return answer ? route.fulfill({ json: answer }) : route.fulfill({ status: 204 });
  });
}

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

async function apart(first: Locator, second: Locator): Promise<void> {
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

    test("the results", async ({ page }, info) => {
      await standIn(page);
      await page.goto(`/#job=${ID}`);
      await expect(page.getByText(/km² burned/)).toBeVisible();
      await page.screenshot({ path: info.outputPath("area.png") });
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
      for (const tab of ["Buildings", "Recovery", "Reasons", "Area"]) {
        await page.getByRole("tab", { name: tab }).click();
        await expect(page.getByRole("tab", { name: "Reasons" })).toBeInViewport({ ratio: 1 });
        await expect(page.getByRole("tabpanel")).not.toHaveText(/Loading|Looking|Drawing/);
        await fits(page, width);
        await page.screenshot({ path: info.outputPath(`${tab}.png`) });
      }
    });

    test("the credits", async ({ page }) => {
      await page.goto("/#credits");
      await expect(page.getByRole("heading", { name: "Credits and privacy" })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
    });
  });
}

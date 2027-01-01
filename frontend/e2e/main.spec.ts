import { expect, type Page, test } from "@playwright/test";

// A corner of the Kingston fire of 2025, small enough for one or two squares. It stands in for
// the fire list, so that the test does not need the fires table. Everything else is real.
const FIRE = {
  type: "Feature",
  geometry: {
    type: "Polygon",
    coordinates: [
      [
        [-53.155, 47.845],
        [-53.135, 47.845],
        [-53.135, 47.86],
        [-53.155, 47.86],
        [-53.155, 47.845],
      ],
    ],
  },
  properties: {
    id: 1,
    source: "nbac",
    source_id: "test",
    name: "Kingston corner",
    year: 2025,
    start_date: "2025-08-03",
    end_date: "2025-08-25",
    dates_disagree: false,
    area_ha: 249,
    prescribed: false,
    has_outline: true,
  },
};
const DISCLAIMER = "Likely affected, from 10 m satellite data. Not a damage assessment.";

// Answers that belong to the flow: no recovery yet, and a class that is not in the square.
const EXPECTED = [/404 .*\/recovery$/, /422 .*\/explain$/];

/** Everything that the page complains about, such as a source that the security policy blocks. */
function complaints(page: Page): string[] {
  const found: string[] = [];
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const text = `${message.text()} ${message.location().url}`;
    if (!EXPECTED.some((answer) => answer.test(text))) found.push(text);
  });
  page.on("pageerror", (error) => found.push(error.message));
  return found;
}

/** How long the first picture of the burn map takes, from asking for it until it is there (spec §13). */
async function firstTileMs(page: Page): Promise<number> {
  const isTile = (url: string) => /\/layers\/\w+\/tiles\//.test(url);
  await page.waitForRequest((request) => isTile(request.url()), { timeout: 8 * 60_000 });
  const asked = Date.now();
  const answer = await page.waitForResponse((found) => isTile(found.url()) && found.ok());
  await answer.finished();
  return Date.now() - asked;
}

test("from a fire to its burn map, buildings, recovery and explanation", async ({ page }, info) => {
  const wrong = complaints(page);
  await page.route(/\/api\/v1\/fires\?/, (route) =>
    route.fulfill({ json: { type: "FeatureCollection", features: [FIRE], truncated: false } }),
  );
  await page.route(/\/api\/v1\/fires\/1$/, (route) => route.fulfill({ json: FIRE }));

  await page.goto("/");
  await page.getByRole("button", { name: /Kingston corner/ }).click();
  await expect(page.getByText(/^2\.\d km²$/)).toBeVisible();
  await expect(page.getByLabel("First day").first()).not.toHaveValue("");
  const firstTile = firstTileMs(page);
  await page.getByRole("button", { name: "Map the burn" }).click();

  await expect(page.getByRole("tab", { name: "Severity" })).toBeVisible({ timeout: 8 * 60_000 });
  expect(page.url()).toMatch(/#job=[0-9a-f-]{36}$/);
  const ms = await firstTile;
  console.log(`first map tile after ${ms.toFixed(0)} ms`);
  expect(ms).toBeLessThan(2000);
  await expect(page.getByText(DISCLAIMER)).toBeVisible();
  await expect(page.getByText(/^About \d+\.\d km² burned\.$/)).toBeVisible();
  await expect(page.getByText("Newest optical image")).toBeVisible();

  // The result layer comes through the API, and so does the photo beside it.
  const photo = page.waitForResponse(
    (answer) => /\/layers\/before\/tiles\//.test(answer.url()) && answer.status() === 200,
  );
  await page.getByLabel("Compare with the photo before the fire").check();
  await photo;
  await page.getByRole("slider").press("ArrowLeft");
  await expect(page.getByRole("slider")).toHaveValue("49");
  await page.getByLabel("Compare with the photo before the fire").uncheck();

  // A click tells what the map shows there, on the flat map and in 3D. The area is in the middle.
  const note = page.locator(".maplibregl-popup");
  for (const raised of [false, true]) {
    if (raised) {
      const heights = page.waitForResponse(/elevation-tiles-prod/);
      await page.getByRole("button", { name: "3D" }).click();
      await heights;
      await page.waitForTimeout(2000); // until it is tilted
    }
    await page.locator(".frame > .map").click();
    await expect(note).toContainText(/Ground.*(severity|Unburned)/);
    await expect(note).toContainText("Seen by");
    await note.getByRole("button").click();
  }

  // The forest alone, from the land map that the worker loaded.
  const forest = page.getByRole("region", { name: "Forest" });
  await expect(forest).toContainText(/km² of forest burned/);
  const trees = page.waitForResponse(
    (answer) => /\/layers\/forest\/tiles\//.test(answer.url()) && answer.status() === 200,
  );
  await forest.getByRole("button", { name: "Only forest on the map" }).click();
  await trees;
  await page.waitForTimeout(1500);
  await page.screenshot({ path: info.outputPath("forest.png") });
  await forest.getByRole("button", { name: "Only forest on the map" }).click();

  const property = page.getByRole("region", { name: "Property" });
  await expect(property).toContainText(/likely affected|not loaded/);
  await expect(property).toContainText("Nobody has checked the buildings themselves.");
  await page.getByRole("button", { name: "3D" }).click(); // flat again
  await page.waitForTimeout(1500);
  await page.screenshot({ path: info.outputPath("property.png") });

  await page.getByRole("tab", { name: "Buildings" }).click();
  await expect(
    page.getByRole("heading", { name: "Likely affected" }).or(page.getByText(/not loaded/)).first(),
  ).toBeVisible();

  await page.getByRole("tab", { name: "Recovery" }).click();
  await page.getByRole("button", { name: "Map the recovery" }).click();
  // Stop it, and go on from there.
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText("You stopped this analysis")).toBeVisible({ timeout: 15_000 });
  const greenness = page.waitForResponse(
    (answer) => /\/recovery\/20\d\d\/tiles\//.test(answer.url()) && answer.status() === 200,
    { timeout: 8 * 60_000 },
  );
  await page.getByRole("button", { name: "Go on" }).click();
  // The line in the chart. The introduction above it has the same words in a sentence.
  await expect(page.getByText("Unburned forest nearby", { exact: true })).toBeVisible({
    timeout: 8 * 60_000,
  });
  await greenness;
  const key = page.getByRole("region", { name: "Map key" });
  await expect(key.getByLabel("Map shows")).toHaveValue(/^recovery-20\d\d$/);
  await expect(key).toContainText("Like the forest nearby");
  await page.waitForTimeout(1500);
  await page.screenshot({ path: info.outputPath("recovery.png") });

  await page.getByRole("tab", { name: "Reasons" }).click();
  await page.getByLabel("Square").selectOption("1");
  await page.getByLabel("Class").selectOption("High severity");
  await page.getByRole("button", { name: "Show what the model saw" }).click();
  await expect(page.getByText(/The stronger the pink|did not find/)).toBeVisible({
    timeout: 60_000,
  });

  // The same address shows the same map again.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Kingston corner" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Severity" })).toBeVisible();

  await page.getByRole("link", { name: "Credits" }).click();
  await expect(page.getByRole("heading", { name: "Credits", exact: true })).toBeVisible();
  expect(wrong).toEqual([]);
});

/**
 * Records the demo video (T-10.3): the real app with real results, and captions on the screen.
 *
 *   node demo/record.mjs OUTPUT.webm
 *
 * It needs the built app on http://127.0.0.1:5173 (npm run build, npm run preview) and an API with
 * AUTH_DISABLED, a worker and the explain service. That API must already have the map of Kingston
 * with the suggested dates, and a map with its recovery of the fire that started on Jun 28, 2017.
 *
 * Buildings are not marked on the map in the video, because nobody but the owner of a map may see
 * which ones are likely affected (spec §15.5). Their number stays.
 */
/* global Buffer, addEventListener, clearInterval, console, document, performance, process, setInterval */
import { spawn } from "node:child_process";
import { readdirSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";

import { chromium } from "@playwright/test";

const OUTPUT = process.argv[2] ?? "demo.webm";
const FPS = 25;
const SIZE = { width: 1920, height: 1080 };

// Playwright brings a small ffmpeg, which can only write WebM.
const browsers = process.env.PLAYWRIGHT_BROWSERS_PATH ?? path.join(homedir(), "AppData/Local/ms-playwright");
const folder = readdirSync(browsers).filter((name) => name.startsWith("ffmpeg-")).sort().at(-1);
const ffmpeg = spawn(
  path.join(browsers, folder, "ffmpeg-win64.exe"),
  ["-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-c:v", "mjpeg", "-i", "pipe:0"].concat(
    ["-y", "-an", "-r", String(FPS), "-c:v", "vp8", "-qmin", "2", "-qmax", "34", "-crf", "8"],
    ["-b:v", "8M", "-deadline", "realtime", "-speed", "6", "-threads", "6", OUTPUT],
  ),
  { stdio: ["pipe", "inherit", "inherit"] },
);

const browser = await chromium.launch({ channel: process.env.E2E_BROWSER ?? "msedge" });
const page = await browser.newPage({ viewport: SIZE });

// The newest picture of the page, written again and again at a fixed rate.
let picture = null;
let rolling = false;
let written = 0;
let rolled = 0;
let last = performance.now();
const screen = await page.context().newCDPSession(page);
screen.on("Page.screencastFrame", ({ data, sessionId }) => {
  picture = Buffer.from(data, "base64");
  void screen.send("Page.screencastFrameAck", { sessionId });
});
await screen.send("Page.startScreencast", { format: "jpeg", quality: 92, maxWidth: SIZE.width, maxHeight: SIZE.height });
const clock = setInterval(() => {
  const now = performance.now();
  if (rolling && picture) rolled += now - last;
  last = now;
  while (written < (rolled / 1000) * FPS) {
    ffmpeg.stdin.write(picture);
    written += 1;
  }
}, 10);

const wait = (ms) => page.waitForTimeout(ms);
/** Time to read a text once, without hurry. */
const reading = (text) => 1500 + text.length * 62;

/** What lies over the app: the caption, the full-screen cards and a pointer. */
async function overlay() {
  await page.evaluate(() => {
    if (document.getElementById("demo-caption")) return;
    const add = (id, css) => {
      const element = document.createElement("div");
      element.id = id;
      element.style.cssText = `position:fixed;pointer-events:none;box-sizing:border-box;${css}`;
      document.body.append(element);
      return element;
    };
    add(
      "demo-caption",
      "z-index:99998;left:505px;top:78px;max-width:850px;padding:18px 26px;border-radius:12px;" +
        "background:#2b1230;color:#fff;font-size:29px;line-height:1.35;opacity:0;transition:opacity .3s",
    );
    const pointer = add(
      "demo-pointer",
      "z-index:99999;width:34px;height:34px;margin:-17px;border-radius:50%;left:-99px;top:0;" +
        "background:#a80f5855;border:3px solid #a80f58;transition:transform .15s",
    );
    add(
      "demo-card",
      "z-index:100000;inset:0;padding:0 260px;display:flex;flex-direction:column;justify-content:center;" +
        "background:#2b1230;color:#fff;opacity:0;transition:opacity .5s",
    );
    addEventListener("mousemove", (event) => {
      pointer.style.left = `${event.clientX}px`;
      pointer.style.top = `${event.clientY}px`;
    }, true);
    addEventListener("mousedown", () => (pointer.style.transform = "scale(.6)"), true);
    addEventListener("mouseup", () => (pointer.style.transform = ""), true);
  });
}

/** Show a caption. Its reading time starts now: whatever comes next can happen while it is read. */
let readUntil = 0;
async function say(text) {
  await wait(Math.max(0, readUntil - performance.now()));
  await page.evaluate((words) => {
    const caption = document.getElementById("demo-caption");
    caption.textContent = words;
    caption.style.opacity = "1";
  }, text);
  console.log(`${(written / FPS).toFixed(0).padStart(4)} s  ${text}`);
  readUntil = performance.now() + reading(text);
}
async function quiet() {
  await wait(Math.max(0, readUntil - performance.now()));
  await page.evaluate(() => (document.getElementById("demo-caption").style.opacity = "0"));
  await wait(300);
}

async function card(title, lines, extra = 0) {
  await quiet();
  await page.evaluate(
    ([heading, rows]) => {
      const element = document.getElementById("demo-card");
      const text = (tag, words, css) => {
        const part = document.createElement(tag);
        part.textContent = words;
        part.style.cssText = css;
        return part;
      };
      element.replaceChildren(
        text("div", heading, "font-size:84px;font-weight:800;color:#d9dc6a;margin-bottom:34px;line-height:1.1"),
        ...rows.map((row) => text("div", row, "font-size:38px;line-height:1.4;margin:10px 0")),
      );
      element.style.opacity = "1";
    },
    [title, lines],
  );
  console.log(`${(written / FPS).toFixed(0).padStart(4)} s  [${title}] ${lines.join(" ")}`);
  await wait(reading(title + lines.join(" ")) + extra);
}
async function cardAway() {
  await page.evaluate(() => (document.getElementById("demo-card").style.opacity = "0"));
  await wait(600);
}

let mouse = { x: 1000, y: 620 };
async function moveTo(x, y) {
  const from = mouse;
  const steps = 28;
  for (let i = 1; i <= steps; i += 1) {
    const ease = 0.5 - Math.cos((Math.PI * i) / steps) / 2;
    await page.mouse.move(from.x + (x - from.x) * ease, from.y + (y - from.y) * ease);
    await wait(12);
  }
  mouse = { x, y };
}
async function point(locator) {
  await locator.scrollIntoViewIfNeeded();
  const box = await locator.boundingBox();
  await moveTo(box.x + Math.min(box.width / 2, 160), box.y + box.height / 2);
}
async function click(locator) {
  await point(locator);
  await wait(250);
  await page.mouse.down();
  await wait(90);
  await page.mouse.up();
}
async function choose(locator, value) {
  await point(locator);
  await wait(250);
  await locator.selectOption(value);
}
const button = (name) => page.getByRole("button", { name });
const shows = page.getByLabel("Map shows");

// The number of buildings stays, their places do not.
await page.route(/\/api\/v1\/jobs\/[^/]+\/assets$/, async (route) => {
  const answer = await route.fetch();
  const found = await answer.json();
  found.assets.features = [];
  await route.fulfill({ response: answer, json: found });
});

await page.goto("http://127.0.0.1:5173/");
await page.getByRole("list", { name: "Fires" }).waitFor();
await overlay();
await wait(4000);
await page.evaluate(() => (document.getElementById("demo-card").style.opacity = "1"));
await wait(700);
rolling = true;

await card("TerraScan", ["Maps of what a wildfire burned, made from free satellite images."]);
await card("August 2025, Kingston, Newfoundland", [
  "A wildfire burned along the coast. Nearly 200 structures were lost.",
  "For days, smoke and danger kept people from counting them.",
  "What can satellites tell in the meantime?",
]);
await cardAway();

await say("TerraScan knows the wildfires of Canada since 2017. You can also draw an area yourself.");
await wait(1500);
await choose(page.getByLabel("Year"), "2025");
await wait(1200);
await say("This is the Kingston fire.");
const kingston = button(/^Kingston/);
await kingston.waitFor();
await point(kingston);
await wait(1200);
await click(kingston);
await button("Map the burn").waitFor();
await say("It suggests which days to compare: weeks before the fire, and weeks after it.");
await wait(5500);
await say("This map was made earlier, so it opens within seconds. A new one of about this size took 73 seconds in our load test.");
await wait(4500);
await click(button("Map the burn"));
await page.getByRole("tab", { name: "Severity" }).waitFor({ timeout: 300_000 });
await wait(3500);

await say("Two neural networks made this map, one for optical images and one for radar. Red: most plants are gone. Yellow: many usually survive.");
await moveTo(1160, 480);
await wait(3500);
await say("Click any place to see what was found there.");
await moveTo(1240, 660);
await page.mouse.down();
await page.mouse.up();
await wait(3800);
await page.locator(".maplibregl-popup button").click();

await say("Compare it with the satellite photo from before the fire.");
await click(page.getByLabel("Compare with the photo before the fire"));
await wait(2500);
const slider = page.getByRole("slider");
await slider.focus();
for (const [key, times] of [["ArrowLeft", 32], ["ArrowRight", 55], ["ArrowLeft", 23]]) {
  for (let i = 0; i < times; i += 1) {
    await slider.press(key);
    await wait(45);
  }
}
await click(page.getByLabel("Compare with the photo before the fire"));

await choose(shows, "after");
await say("The photo from after the fire shows the burn scar.");
await wait(4000);
await choose(shows, "radar");
await say("Radar sees through smoke and clouds. At Kingston it gave the first image, 12 days after the start.");
await wait(6000);
await choose(shows, "best");
await say("In 3D you see how the fire lies in the land. Heights are doubled.");
await click(button("3D"));
await wait(6500);
await click(button("3D"));
await quiet();

const property = page.getByRole("region", { name: "Property" });
await say("It counts buildings and roads on burned ground: 189 buildings are likely affected. In this video, we do not show where they are.");
await point(property.getByText("likely affected", { exact: true }));
await wait(8000);
await say("The official count is nearly 200. That close match is partly luck: the number depends on how complete the building data is.");
await wait(7000);

await say("How do the plants come back? Here is an older fire, from 2017.");
await click(page.getByRole("link", { name: "My maps" }));
await page.getByRole("list", { name: "Maps" }).waitFor();
await wait(2500);
await click(page.getByRole("list", { name: "Maps" }).getByRole("link").or(page.getByRole("list", { name: "Maps" }).getByRole("button")).filter({ hasText: "Jun 28, 2017" }).first());
await page.getByRole("tab", { name: "Recovery" }).waitFor();
await wait(1500);
await click(page.getByRole("tab", { name: "Recovery" }));
const summer = (year) => page.getByRole("button", { name: year, exact: true });
await summer("2018").waitFor();
await click(summer("2018"));
await say("One map for each summer. Green means: like the unburned forest nearby.");
await wait(3500);
for (const year of ["2020", "2022", "2024", "2026"]) {
  await click(summer(year));
  await wait(1700);
}
await say("After nine summers, the worst burned ground is still at 5% of the level of that forest.");
await page.getByText("Unburned forest nearby", { exact: true }).scrollIntoViewIfNeeded();
await wait(6000);

await say("Why did the model decide like this? Pick a square, and it shows which ground counted most.");
await click(page.getByRole("tab", { name: "Reasons" }));
await choose(page.getByLabel("Square"), { index: 2 });
await choose(page.getByLabel("Class"), { label: "High severity" });
await click(button("Show what the model saw"));
await page.getByText(/The stronger the pink|did not find/).waitFor({ timeout: 60_000 });
await wait(6000);

await card("How good is it?", [
  "Tested on 43 fires in Newfoundland and Labrador that the models never saw.",
  "It finds 98% of the burned ground, and 90% of what it marks had burned.",
  "How badly it burned is less sure: mean IoU 0.567, and it shows too much Low.",
  "For severity at Kingston, a simpler method was better.",
]);
await card("What it cannot do", [
  "It has to wait for a satellite: 4 days in the typical case, 12 at Kingston.",
  "One pixel is 10 m wide. It shows where to look first, not whether a house was damaged.",
  "It does not replace an official damage assessment.",
]);
await card("Try it", [
  "blue-mud-041568e0f.4.azurestaticapps.net",
  "github.com/Minhajul99/TerraScan",
  "Images: Copernicus Sentinel-1 and Sentinel-2. Background map and fires: Natural Resources Canada.",
  "Land cover: ESA WorldCover 2021. All licences are on the credits page of the app.",
  "Buildings and roads: OpenStreetMap contributors and Microsoft. Heights: Terrain Tiles on AWS.",
], 1500);

rolling = false;
clearInterval(clock);
console.log(`${(written / FPS).toFixed(0)} s in all`);
ffmpeg.stdin.end();
await new Promise((done) => ffmpeg.on("close", done));
await browser.close();

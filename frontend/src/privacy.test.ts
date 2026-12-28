/** The privacy policy is a page of its own, without any script (ADR 0044). */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { staticWebApp } from "../headers";

const page = new DOMParser().parseFromString(
  readFileSync(join(process.cwd(), "privacy.html"), "utf8"),
  "text/html",
);
const text = page.body.textContent.replace(/\s+/g, " ");

test("needs no script and no sign-in", () => {
  expect(page.querySelectorAll("script, iframe, form")).toHaveLength(0);
  expect(staticWebApp("/api/v1").routes).toContainEqual({
    route: "/privacy",
    rewrite: "/privacy.html",
  });
});

test("says who is responsible, and how to write to them and to the commissioner", () => {
  expect(text).toMatch(/The owner of TerraScan is responsible/);
  const links = [...page.querySelectorAll("a")].map((link) => link.getAttribute("href"));
  expect(links).toContain("mailto:mminhajula@mun.ca");
  expect(links).toContain("https://www.priv.gc.ca/en/report-a-concern/");
  expect(links).toContain("/");
});

test("says what Google gives, what it is used for, and who else gets it", () => {
  const google = page.querySelector("#google")?.parentElement?.textContent ?? "";
  expect(google).toMatch(/name and email address/);
  expect(google).toMatch(/only to/);
  expect(google).toMatch(/not sell/);
});

test.each([
  [/birthday, phone number and picture/],
  [/city, province or state and country/],
  [/Natural Resources Canada/],
  [/EOX IT Services in Austria/],
  [/Amazon Web Services in the United States/],
  [/technical records for 30 days/],
  [/backups.* 7 days/],
  [/within 30 days/],
  [/outside Canada/],
  [/no advertising and no tracking/],
])("names %s", (part) => {
  expect(text).toMatch(part);
});

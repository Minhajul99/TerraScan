/** Our own page for unknown addresses. The one of Azure loads scripts from other servers. */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { staticWebApp } from "../headers";

test("an unknown address shows a page of ours, without any script or foreign address", () => {
  expect(staticWebApp("/api/v1").responseOverrides).toEqual({
    "404": { rewrite: "/not-found.html" },
  });
  const html = readFileSync(join(process.cwd(), "not-found.html"), "utf8");
  const page = new DOMParser().parseFromString(html, "text/html");
  expect(page.querySelectorAll("script, iframe, form")).toHaveLength(0);
  expect(html).not.toMatch(/https?:\/\//);
  expect(page.querySelector("a")?.getAttribute("href")).toBe("/");
});

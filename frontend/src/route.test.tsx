import { act, renderHook } from "@testing-library/react";

import { goHome, goToJob, UNNAMED, useRoute } from "./route";

const ID = "3f2b8c1e-0000-4000-8000-00000000abcd";

beforeEach(() => {
  window.history.replaceState(null, "", "/");
});

test("the address keeps the job, and the browser its title", () => {
  const { result } = renderHook(useRoute);
  expect(result.current).toEqual({ page: "home" });
  act(() => {
    goToJob(ID, "Kingston");
  });
  expect(window.location.hash).toBe(`#job=${ID}`);
  expect(result.current).toEqual({ page: "job", id: ID, title: "Kingston" });
  act(goHome);
  expect(result.current).toEqual({ page: "home" });
});

test.each([
  [`#job=${ID}`, { page: "job", id: ID, title: UNNAMED }],
  ["#credits", { page: "credits" }],
  ["#profile", { page: "profile" }],
  ["#maps", { page: "maps" }],
  ["#job=../../fires", { page: "home" }],
  [`#job=${ID}/assets`, { page: "home" }],
  ["#", { page: "home" }],
])("reads %s", (hash, route) => {
  window.history.replaceState(null, "", hash);
  expect(renderHook(useRoute).result.current).toEqual(route);
});

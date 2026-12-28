import { answer } from "../test/api";
import { ApiError, request } from "./client";

test("sends a body as JSON and returns the answer", async () => {
  const calls = answer({ "/windows/suggest": { area_km2: 5 } });
  await expect(request({ path: "/windows/suggest", body: { a: 1 } })).resolves.toEqual({
    area_km2: 5,
  });
  expect(calls[0]).toEqual({ method: "POST", path: "/windows/suggest", body: { a: 1 } });
});

test("passes on the code and message of the API", async () => {
  answer({ "/fires": new ApiError("too_large", "The area is larger than 500 km².") });
  await expect(request({ path: "/fires" })).rejects.toMatchObject({
    code: "too_large",
    message: "The area is larger than 500 km².",
  });
});

test("explains a server that cannot be reached", async () => {
  global.fetch = jest.fn().mockRejectedValue(new TypeError("Failed to fetch"));
  await expect(request({ path: "/fires" })).rejects.toMatchObject({
    code: "unreachable",
    message: expect.stringMatching(/does not answer/) as string,
  });
});

test("explains an answer that is not from the API, such as a proxy page", async () => {
  global.fetch = jest.fn().mockResolvedValue({
    ok: false,
    status: 502,
    json: () => Promise.reject(new SyntaxError("not JSON")),
  });
  await expect(request({ path: "/fires" })).rejects.toMatchObject({ code: "unreachable" });
});

test("an answer without content is no error", async () => {
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    status: 204,
    json: () => Promise.reject(new SyntaxError("nothing there")),
  });
  await expect(request({ path: "/account/delete", body: {} })).resolves.toBeUndefined();
});

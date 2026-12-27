import { authHeaders, setTokenSource } from "./token";

afterEach(() => {
  setTokenSource(null);
});

test("sends nothing without a sign-in", async () => {
  expect(await authHeaders()).toEqual({});
});

test("puts the token in a header", async () => {
  setTokenSource(() => Promise.resolve("secret"));
  expect(await authHeaders()).toEqual({ Authorization: "Bearer secret" });
});

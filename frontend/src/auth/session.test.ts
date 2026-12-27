import { waitFor } from "@testing-library/react";

import { ApiError, request } from "../api/client";
import { answer } from "../test/api";
import { FakeIdentity } from "../test/identity";
import { getSession, resetSession, signIn, signOut, startSession } from "./session";

beforeEach(() => {
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});
afterEach(resetSession);

const sent = () => jest.mocked(fetch).mock.calls[0]?.[1]?.headers;

test("without a sign-in there is no token", async () => {
  answer({ "/fires": 1 });
  await request({ path: "/fires" });
  expect(getSession()).toEqual({ state: "off" });
  expect(sent()).not.toHaveProperty("Authorization");
});

test("a visitor is signed out", async () => {
  const start = startSession(new FakeIdentity(null));
  expect(getSession()).toEqual({ state: "starting" });
  await start;
  expect(getSession()).toEqual({ state: "out", notice: null });
});

test("sends the token of the user, and asks for it again each time", async () => {
  const identity = new FakeIdentity("first");
  await startSession(identity);
  expect(getSession()).toEqual({ state: "in" });
  answer({ "/fires": 1 });
  await request({ path: "/fires" });
  expect(sent()).toMatchObject({ Authorization: "Bearer first" });
  identity.value = "second";
  answer({ "/fires": 1 });
  await request({ path: "/fires" });
  expect(sent()).toMatchObject({ Authorization: "Bearer second" });
});

test("asks to sign in again when the token cannot be renewed", async () => {
  const identity = new FakeIdentity("first");
  await startSession(identity);
  identity.value = null;
  const calls = answer({ "/fires": 1 });
  await expect(request({ path: "/fires" })).rejects.toMatchObject({ code: "unauthorised" });
  expect(calls).toEqual([]);
  expect(getSession()).toMatchObject({ state: "out", notice: /has ended/ });
});

test("asks to sign in again when the API refuses the token", async () => {
  await startSession(new FakeIdentity("first"));
  answer({ "/fires": new ApiError("unauthorised", "Sign in to use this.") });
  await expect(request({ path: "/fires" })).rejects.toMatchObject({ code: "unauthorised" });
  expect(getSession()).toMatchObject({ state: "out", notice: /has ended/ });
});

test("stays signed in while the sign-in service does not answer", async () => {
  const identity = new FakeIdentity("first");
  await startSession(identity);
  identity.token = () => Promise.reject(new Error("no network"));
  answer({ "/fires": 1 });
  await expect(request({ path: "/fires" })).rejects.toMatchObject({ code: "sign_in_unavailable" });
  expect(getSession()).toEqual({ state: "in" });
});

test("comes back to the same page, with its title", async () => {
  window.history.replaceState({ title: "Kingston" }, "", "/#job=7");
  const before = new FakeIdentity(null);
  await startSession(before);
  signIn();
  expect(before.asked).toEqual(["sign-in"]);

  // Microsoft sends the browser to the start page, and the app starts again.
  resetSession();
  window.history.replaceState(null, "", "/");
  await startSession(new FakeIdentity("token"));
  expect(window.location.hash).toBe("#job=7");
  expect(window.history.state).toEqual({ title: "Kingston" });
  expect(window.sessionStorage).toHaveLength(0);
});

test("does not go to a page that somebody else put there", async () => {
  window.sessionStorage.setItem("terrascan-place", '{"hash":"https://evil.example/","state":null}');
  await startSession(new FakeIdentity("token"));
  expect(window.location.href).toBe("http://localhost/");
});

test("one sign-in at a time, and an account can be made", async () => {
  const identity = new FakeIdentity(null);
  await startSession(identity);
  signIn("sign-up");
  signIn("sign-up");
  expect(identity.asked).toEqual(["sign-up"]);
});

test("says when the sign-in page cannot be reached, and can try again", async () => {
  const identity = new FakeIdentity(null);
  await startSession(identity);
  const works = identity.signIn;
  identity.signIn = () => Promise.reject(new Error("no network"));
  signIn();
  await waitFor(() => {
    expect(getSession()).toMatchObject({ state: "out", notice: /does not answer/ });
  });
  identity.signIn = works;
  signIn();
  expect(identity.asked).toEqual(["sign-in"]);
});

test("says when a sign-in did not finish", async () => {
  const identity = new FakeIdentity(null);
  identity.start = () => Promise.reject(new Error("access_denied"));
  await startSession(identity);
  expect(getSession()).toMatchObject({ state: "out", notice: /did not finish/ });
});

test("signs out", async () => {
  const identity = new FakeIdentity("token");
  await startSession(identity);
  signOut();
  expect(identity.asked).toEqual(["sign-out"]);
});

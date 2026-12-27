import { act, fireEvent, render, screen, within } from "@testing-library/react";

import { answer } from "../test/api";
import { FakeIdentity } from "../test/identity";
import { Gate } from "./Gate";
import { resetSession, startSession } from "./session";

jest.mock("../map/MapView", () => ({ MapView: () => <div>map</div> }));
jest.mock("../App", () => ({ App: () => <div>the app</div> }));

afterEach(() => {
  act(resetSession);
  window.history.replaceState(null, "", "/");
});

async function open(token: string | null) {
  const identity = new FakeIdentity(token);
  render(<Gate />);
  await act(() => startSession(identity));
  return identity;
}

test("shows the app when there is no sign-in, as with a local API", () => {
  render(<Gate />);
  expect(screen.getByText("the app")).toBeInTheDocument();
});

test("shows the app to somebody who is signed in", async () => {
  await open("token");
  expect(screen.getByText("the app")).toBeInTheDocument();
});

test("shows a visitor the map and the options, and asks the API nothing", async () => {
  const calls = answer({});
  await open(null);
  expect(screen.queryByText("the app")).not.toBeInTheDocument();
  expect(screen.getByText("map")).toBeInTheDocument();
  expect(screen.getAllByRole("listitem")).toHaveLength(5);
  expect(screen.queryByRole("list", { name: "Steps" })).not.toBeInTheDocument();
  expect(calls).toEqual([]);
});

test("explains an option, and that it needs an account", async () => {
  await open(null);
  fireEvent.click(screen.getByText("Follow the recovery"));
  expect(screen.getByText(/each summer after the fire/)).toBeInTheDocument();
  expect(screen.getByText(/need an account/)).toBeInTheDocument();
});

test("a visitor can make an account or sign in", async () => {
  const identity = await open(null);
  fireEvent.click(screen.getByRole("button", { name: "Create a free account" }));
  expect(identity.asked).toEqual(["sign-up"]);
});

test("the header has a sign-in too", async () => {
  const identity = await open(null);
  const header = within(screen.getByRole("banner"));
  fireEvent.click(header.getByRole("button", { name: "Sign in" }));
  expect(identity.asked).toEqual(["sign-in"]);
});

test("tells somebody whose sign-in ended what to do", async () => {
  const identity = await open("token");
  identity.start = () => Promise.reject(new Error("cancelled"));
  await act(() => startSession(identity));
  expect(screen.getByRole("alert")).toHaveTextContent("did not finish");
});

test("the credits are open to everybody", async () => {
  window.history.replaceState(null, "", "/#credits");
  await open(null);
  expect(screen.getByRole("heading", { name: "Privacy" })).toBeInTheDocument();
});

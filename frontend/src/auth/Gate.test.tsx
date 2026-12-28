import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import { answer } from "../test/api";
import { FakeIdentity } from "../test/identity";
import { Gate } from "./Gate";
import { resetProfile } from "./profile";
import { resetSession, signOutForGood, startSession } from "./session";

jest.mock("../map/MapView", () => ({ MapView: () => <div>map</div> }));
jest.mock("../App", () => ({ App: () => <div>the app</div> }));

afterEach(() => {
  act(resetSession);
  resetProfile();
  window.sessionStorage.clear();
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
  expect(header.queryByRole("link", { name: "My maps" })).not.toBeInTheDocument();
  fireEvent.click(header.getByRole("button", { name: "Sign in" }));
  expect(identity.asked).toEqual(["sign-in"]);
});

test("tells somebody whose sign-in ended what to do", async () => {
  const identity = await open("token");
  identity.start = () => Promise.reject(new Error("cancelled"));
  await act(() => startSession(identity));
  expect(screen.getByRole("alert")).toHaveTextContent("did not finish");
});

test("tells once that the account is deleted", async () => {
  const identity = await open("token");
  act(signOutForGood);
  expect(identity.asked).toEqual(["sign-out"]);
  await act(() => startSession(new FakeIdentity(null))); // back from Microsoft
  expect(screen.getByRole("alert")).toHaveTextContent("Your account is deleted.");
  await act(() => startSession(new FakeIdentity(null)));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("the credits are open to everybody", async () => {
  window.history.replaceState(null, "", "/#credits");
  await open(null);
  expect(screen.getByRole("heading", { name: "Credits" })).toBeInTheDocument();
});

test("a visitor finds the privacy policy", async () => {
  await open(null);
  expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
});

/** Microsoft, with somebody who has these names. */
function graph(me: object): RequestInit[] {
  const saved: RequestInit[] = [];
  global.fetch = jest.fn((_url: string, options: RequestInit) => {
    if (options.method === "PATCH") saved.push(options);
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(me) });
  }) as unknown as typeof fetch;
  return saved;
}

async function arrive() {
  const identity = new FakeIdentity("token");
  identity.forProfile = "for-microsoft";
  render(<Gate />);
  await act(() => startSession(identity));
  return identity;
}

test("a new account without names asks for them once, before the app", async () => {
  const saved = graph({ givenName: null, surname: null });
  await arrive();
  expect(screen.getByRole("heading", { name: "Finish your account" })).toBeInTheDocument();
  expect(screen.queryByText("the app")).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Your profile" })).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("First name"), { target: { value: "Anna" } });
  fireEvent.change(screen.getByLabelText("Last name"), { target: { value: "Smith" } });
  fireEvent.click(screen.getByRole("button", { name: "Go to the map" }));
  await waitFor(() => {
    expect(screen.getByText("the app")).toBeInTheDocument();
  });
  expect(saved).toHaveLength(1);
});

test("asks only for the part that Google did not give", async () => {
  graph({ givenName: "Anna", surname: "" });
  await arrive();
  expect(screen.getByLabelText("First name")).toHaveValue("Anna");
  expect(screen.getByLabelText("Last name")).toHaveValue("");
});

test("somebody with names goes straight to the app, and is not checked again", async () => {
  graph({ givenName: "Anna", surname: "Smith" });
  await arrive();
  expect(screen.getByText("the app")).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledTimes(1);
  resetProfile();
  await arrive();
  expect(fetch).toHaveBeenCalledTimes(1);
});

test("the app opens when Microsoft does not give the profile", async () => {
  global.fetch = jest.fn(() => Promise.reject(new TypeError("no network")));
  await arrive();
  expect(screen.getByText("the app")).toBeInTheDocument();
});

test("the app does not wait for a slow profile", async () => {
  jest.useFakeTimers();
  try {
    global.fetch = jest.fn(() => new Promise<Response>(() => undefined));
    const identity = new FakeIdentity("token");
    identity.forProfile = "for-microsoft";
    render(<Gate />);
    let started: Promise<void> | undefined;
    act(() => {
      started = startSession(identity);
    });
    await act(async () => {
      await jest.advanceTimersByTimeAsync(4000);
      await started;
    });
    expect(screen.getByText("the app")).toBeInTheDocument();
  } finally {
    jest.useRealTimers();
  }
});

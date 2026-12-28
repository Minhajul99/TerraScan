import { act, fireEvent, render, screen } from "@testing-library/react";

import { FakeIdentity } from "../test/identity";
import { Account } from "./Account";
import { resetSession, startSession } from "./session";

const account = () => screen.getByRole("button", { name: "Your account" });

afterEach(() => {
  act(resetSession);
});

test("has nothing to offer when there is no sign-in", () => {
  render(<Account />);
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

test("signs in, and out from the menu", async () => {
  render(<Account />);
  const visitor = new FakeIdentity(null);
  await act(() => startSession(visitor));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(visitor.asked).toEqual(["sign-in"]);

  const user = new FakeIdentity("token");
  await act(() => startSession(user));
  expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  fireEvent.click(account());
  expect(screen.getByRole("link", { name: "Your profile" })).toHaveAttribute("href", "#profile");
  expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
  expect(screen.getByRole("link", { name: "My maps" })).toHaveAttribute("href", "#maps");
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(user.asked).toEqual(["sign-out"]);
});

test("the menu closes with Escape, or with a click next to it", async () => {
  render(<Account />);
  await act(() => startSession(new FakeIdentity("token")));
  fireEvent.click(account());
  expect(account()).toHaveAttribute("aria-expanded", "true");
  fireEvent.keyDown(document.body, { key: "Escape" });
  expect(account()).toHaveAttribute("aria-expanded", "false");
  expect(account()).toHaveFocus();
  fireEvent.click(account());
  fireEvent.pointerDown(document.body);
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
});

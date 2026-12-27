import { act, fireEvent, render, screen } from "@testing-library/react";

import { FakeIdentity } from "../test/identity";
import { Account } from "./Account";
import { resetSession, startSession } from "./session";

afterEach(() => {
  act(resetSession);
});

test("has nothing to offer when there is no sign-in", () => {
  render(<Account />);
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

test("signs in and out", async () => {
  render(<Account />);
  const visitor = new FakeIdentity(null);
  await act(() => startSession(visitor));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(visitor.asked).toEqual(["sign-in"]);

  const user = new FakeIdentity("token");
  await act(() => startSession(user));
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(user.asked).toEqual(["sign-out"]);
});

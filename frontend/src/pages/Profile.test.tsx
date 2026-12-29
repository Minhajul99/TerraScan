import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import { ApiError } from "../api/client";
import * as details from "../api/details";
import * as profiles from "../auth/profile";
import { resetSession, startSession } from "../auth/session";
import * as pictures from "../picture";
import { FakeIdentity } from "../test/identity";
import { Profile } from "./Profile";

jest.mock("../auth/profile", () => ({
  ...jest.requireActual<typeof profiles>("../auth/profile"),
  loadProfile: jest.fn(),
  saveNames: jest.fn(),
  clearAccount: jest.fn(),
}));
jest.mock("../api/details");
jest.mock("../picture");

const load = jest.mocked(profiles.loadProfile);
const saveNames = jest.mocked(profiles.saveNames);
const clearAccount = jest.mocked(profiles.clearAccount);
const deleteAccount = jest.mocked(details.deleteAccount);
const loadExtras = jest.mocked(details.loadExtras);
const saveDetails = jest.mocked(details.saveDetails);
const savePicture = jest.mocked(details.savePicture);
const smallPicture = jest.mocked(pictures.smallPicture);

const ANNA = {
  firstName: "Anna",
  lastName: "Smith",
  email: "anna@example.com",
  password: true,
  google: false,
};
const NOWHERE = { city: null, state: null, country: null };
const NOTHING = { birthday: null, phone: null, ...NOWHERE, picture: null };
const HOME = { city: "St. John's", state: null, country: "Canada" };
const PHOTO = "data:image/jpeg;base64,/9j/";
let identity: FakeIdentity;

beforeEach(async () => {
  window.sessionStorage.clear();
  load.mockReset().mockResolvedValue(ANNA);
  saveNames.mockReset().mockResolvedValue(undefined);
  clearAccount.mockReset().mockResolvedValue(undefined);
  deleteAccount.mockReset().mockResolvedValue(undefined);
  loadExtras.mockReset().mockResolvedValue(NOTHING);
  saveDetails.mockReset().mockResolvedValue(NOTHING);
  savePicture
    .mockReset()
    .mockImplementation((picture) => Promise.resolve({ ...NOTHING, picture }));
  smallPicture.mockReset().mockResolvedValue(PHOTO);
  identity = new FakeIdentity("token");
  await act(() => startSession(identity));
});
afterEach(() => {
  act(resetSession);
});

const field = (label: RegExp | string) => screen.getByLabelText(label);
const type = (label: RegExp | string, value: string) =>
  fireEvent.change(field(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const edit = async () =>
  fireEvent.click(await screen.findByRole("button", { name: "Edit details" }));
const shown = (label: string) => screen.getByText(label, { selector: "dt" }).nextElementSibling;

test("shows the details as text, and fields only to edit them", async () => {
  loadExtras.mockResolvedValue({ ...NOTHING, ...HOME, birthday: "1990-08-03" });
  render(<Profile />);
  expect(await screen.findByText("Anna Smith")).toBeInTheDocument();
  expect(shown("City")).toHaveTextContent("St. John's");
  expect(shown("Birthday")).toHaveTextContent(/Aug.* 3, 1990/);
  expect(shown("Phone number")).toHaveTextContent("Not added");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  await edit();
  expect(field("First name")).toHaveFocus();
  type("First name", "Bea");
  press("Cancel");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Edit details" })).toHaveFocus();
  expect(shown("First name")).toHaveTextContent("Anna");
  expect(saveNames).not.toHaveBeenCalled();
});

test("only the names are needed", async () => {
  render(<Profile />);
  await edit();
  for (const name of ["First name", "Last name"]) expect(field(name)).toBeRequired();
  for (const name of [/^Birthday/, /^Phone/, /^City/, /^Province/, /^Country/]) {
    expect(field(name)).not.toBeRequired();
  }
  expect(screen.getAllByText("(optional)")).toHaveLength(5);
  expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled(); // nothing changed
  type("First name", "  ");
  expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
});

test("saves the changes, says so, and shows them", async () => {
  loadExtras.mockResolvedValue({ ...NOTHING, ...HOME });
  render(<Profile />);
  await edit();
  type("First name", " Bea ");
  type(/^City/, "");
  type(/^Phone/, "709 555 0100");
  press("Save changes");
  expect(await screen.findByText("Bea Smith")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Saved");
  expect(screen.getByText("BS")).toBeInTheDocument();
  expect(shown("City")).toHaveTextContent("Not added");
  expect(shown("Phone number")).toHaveTextContent("709 555 0100");
  expect(saveNames.mock.calls[0]?.[0]).toMatchObject({ firstName: "Bea", lastName: "Smith" });
  const phone = "709 555 0100";
  expect(saveDetails).toHaveBeenCalledWith({ birthday: null, ...HOME, phone, city: null });
});

test("sends each part only when it was changed", async () => {
  render(<Profile />);
  await edit();
  type(/^Country/, "Norway");
  press("Save changes");
  await screen.findByText("Saved.");
  expect(saveNames).not.toHaveBeenCalled();
  await edit();
  type("Last name", "Berg");
  press("Save changes");
  await screen.findByText("Saved.");
  expect(saveNames).toHaveBeenCalledTimes(1);
  expect(saveDetails).toHaveBeenCalledTimes(1);
});

test("keeps what was typed when saving fails", async () => {
  saveNames.mockRejectedValue(new ApiError("no_profile", "That did not work."));
  render(<Profile />);
  await edit();
  type("First name", "Ann");
  press("Save changes");
  expect(await screen.findByRole("alert")).toHaveTextContent("did not work");
  expect(field("First name")).toHaveValue("Ann");
});

test("adds, changes and removes a picture", async () => {
  render(<Profile />);
  expect(await screen.findByText("AS")).toBeInTheDocument(); // the initials until then
  const file = new File(["x"], "me.png", { type: "image/png" });
  fireEvent.change(field("Picture file"), { target: { files: [file] } });
  expect(await screen.findByRole("img", { name: "Your picture" })).toHaveAttribute("src", PHOTO);
  expect(smallPicture).toHaveBeenCalledWith(file);
  expect(savePicture).toHaveBeenLastCalledWith(PHOTO);
  expect(screen.getByRole("button", { name: "Change picture" })).toBeInTheDocument();
  press("Remove picture");
  expect(await screen.findByText("AS")).toBeInTheDocument();
  expect(savePicture).toHaveBeenLastCalledWith(null);
});

test("says when a file is not a picture", async () => {
  smallPicture.mockRejectedValue(new ApiError("not_a_picture", "This file cannot be used."));
  render(<Profile />);
  await screen.findByText("AS");
  fireEvent.change(field("Picture file"), { target: { files: [new File(["x"], "me.txt")] } });
  expect(await screen.findByRole("alert")).toHaveTextContent("cannot be used");
  expect(savePicture).not.toHaveBeenCalled();
});

test("says nothing about where things are kept, or how it works", async () => {
  const { container } = render(<Profile />);
  await edit();
  press("Delete account");
  expect(container).not.toHaveTextContent(/Microsoft|database|server|stored|kept|token|account number/i);
});

test("changes a password on the sign-in page", async () => {
  render(<Profile />);
  fireEvent.click(await screen.findByRole("button", { name: "Change password" }));
  expect(identity.asked).toEqual(["password anna@example.com"]);
});

test("somebody with Google has no password here", async () => {
  load.mockResolvedValue({ ...ANNA, password: false, google: true });
  render(<Profile />);
  expect(await screen.findByText(/You sign in with Google/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Change password" })).not.toBeInTheDocument();
});

test("offers both when it is not known how the user signs in", async () => {
  load.mockResolvedValue({ ...ANNA, password: false, google: false });
  render(<Profile />);
  expect(await screen.findByRole("button", { name: "Change password" })).toBeInTheDocument();
  expect(screen.getByText(/If you sign in with Google/)).toBeInTheDocument();
});

test("can try again when the profile does not open", async () => {
  loadExtras.mockRejectedValueOnce(new ApiError("unreachable", "No answer."));
  render(<Profile />);
  const alert = await screen.findByRole("alert");
  fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Anna Smith")).toBeInTheDocument();
});

const AGREE = /I understand/;

test("deletes the account only after the user agreed, and then signs out", async () => {
  render(<Profile />);
  await screen.findByText("Anna Smith");
  expect(screen.queryByLabelText(AGREE)).not.toBeInTheDocument();
  press("Delete account");
  expect(field(AGREE)).toHaveFocus();
  expect(screen.getByRole("button", { name: "Delete my account" })).toBeDisabled();
  fireEvent.click(field(AGREE));
  press("Delete my account");
  await waitFor(() => {
    expect(identity.asked).toEqual(["sign-out"]);
  });
  expect(clearAccount).toHaveBeenCalledTimes(1);
  expect(deleteAccount).toHaveBeenCalledTimes(1);
});

test("the user can keep the account", async () => {
  render(<Profile />);
  await screen.findByText("Anna Smith");
  press("Delete account");
  press("Cancel");
  expect(screen.getByRole("button", { name: "Delete account" })).toHaveFocus();
  expect(deleteAccount).not.toHaveBeenCalled();
  expect(identity.asked).toEqual([]);
});

test.each([
  ["the names", clearAccount],
  ["the maps", deleteAccount],
])("stays signed in to try again when %s cannot be deleted", async (_, part) => {
  part.mockRejectedValueOnce(new ApiError("unreachable", "No answer."));
  render(<Profile />);
  await screen.findByText("Anna Smith");
  press("Delete account");
  fireEvent.click(field(AGREE));
  press("Delete my account");
  expect(await screen.findByRole("alert")).toHaveTextContent("No answer.");
  expect(identity.asked).toEqual([]);
  press("Delete my account");
  await waitFor(() => {
    expect(identity.asked).toEqual(["sign-out"]);
  });
  expect(deleteAccount).toHaveBeenCalled();
});

test("signs out from here too", async () => {
  render(<Profile />);
  await screen.findByText("Anna Smith");
  press("Sign out");
  expect(identity.asked).toEqual(["sign-out"]);
});

test("gives Microsoft time for an account that is only seconds old", async () => {
  render(<Profile />);
  await screen.findByText("Anna Smith");
  expect(load).toHaveBeenCalledWith(profiles.NEW_ACCOUNT_WAITS_MS);
  const longest = profiles.NEW_ACCOUNT_WAITS_MS.reduce((sum, wait) => sum + wait, 0);
  expect(longest).toBeGreaterThanOrEqual(13_000); // seen with a real account, plus a little
  expect(longest).toBeLessThanOrEqual(20_000);
});

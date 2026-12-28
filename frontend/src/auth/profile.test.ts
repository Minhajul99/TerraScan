import {
  clearAccount,
  loadProfile,
  nameIsMissing,
  resetProfile,
  saveAccount,
  setProfileSource,
} from "./profile";

const ME = {
  givenName: "Anna",
  surname: "Smith",
  city: "St. John's",
  state: null,
  country: "Canada",
  mail: null,
  identities: [
    { signInType: "userPrincipalName", issuer: "x.onmicrosoft.com", issuerAssignedId: "1@x.onmicrosoft.com" },
    { signInType: "emailAddress", issuer: "x.onmicrosoft.com", issuerAssignedId: "anna@example.com" },
  ],
};

function microsoft(status: number, data?: unknown): jest.Mock {
  const mock = jest.fn(() =>
    Promise.resolve({ ok: status < 300, status, json: () => Promise.resolve(data) }),
  );
  global.fetch = mock as unknown as typeof fetch;
  return mock;
}

let warn: jest.SpyInstance;

beforeEach(() => {
  warn = jest.spyOn(console, "warn").mockImplementation(() => undefined);
  setProfileSource(() => Promise.resolve("for-microsoft"));
});
afterEach(() => {
  resetProfile();
  warn.mockRestore();
});

test("reads the names, the email address and the way to sign in", async () => {
  const asked = microsoft(200, ME);
  expect(await loadProfile()).toEqual({
    firstName: "Anna",
    lastName: "Smith",
    city: "St. John's",
    state: "",
    country: "Canada",
    email: "anna@example.com",
    password: true,
    google: false,
  });
  const [url, options] = asked.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toMatch(/^https:\/\/graph\.microsoft\.com\/v1\.0\/me\?/);
  expect(options.headers).toEqual({ Authorization: "Bearer for-microsoft" });
});

test.each(["google.com", "accounts.google.com", "https://accounts.google.com"])("reads a Google account of %s", async (issuer) => {
  const identities = [{ signInType: "federated", issuer, issuerAssignedId: "1234" }];
  microsoft(200, { givenName: "Anna", surname: null, mail: "anna@gmail.com", identities });
  const profile = await loadProfile();
  expect(profile).toMatchObject({ email: "anna@gmail.com", password: false, google: true });
  expect(nameIsMissing(profile)).toBe(true);
});

test("asks once, and remembers what was saved", async () => {
  const asked = microsoft(200, ME);
  await loadProfile();
  await loadProfile();
  expect(asked).toHaveBeenCalledTimes(1);
  const saved = microsoft(204);
  const where = { city: " ", state: "NL", country: "Canada" };
  await saveAccount({ firstName: " Ann ", lastName: "Smith-Jones", ...where });
  const [url, options] = saved.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe("https://graph.microsoft.com/v1.0/me");
  expect(options.method).toBe("PATCH");
  expect(JSON.parse(options.body as string)).toEqual({
    givenName: "Ann",
    surname: "Smith-Jones",
    displayName: "Ann Smith-Jones",
    city: null, // removed
    state: "NL",
    country: "Canada",
  });
  expect(await loadProfile()).toMatchObject({ firstName: "Ann", lastName: "Smith-Jones" });
});

test("empties a deleted account, and marks it for the owner", async () => {
  microsoft(200, ME);
  await loadProfile();
  const sent = microsoft(204);
  await clearAccount();
  const [, options] = sent.mock.calls[0] as unknown as [string, RequestInit];
  expect(options.method).toBe("PATCH");
  expect(JSON.parse(options.body as string)).toEqual({
    givenName: null,
    surname: null,
    displayName: "Deleted account",
    city: null,
    state: null,
    country: null,
  });
  const asked = microsoft(200, {});
  await loadProfile(); // nothing is remembered
  expect(asked).toHaveBeenCalledTimes(1);
});

test("an answer without the fields is an empty profile, not a crash", async () => {
  microsoft(200, {});
  expect(await loadProfile()).toEqual({
    firstName: "",
    lastName: "",
    city: "",
    state: "",
    country: "",
    email: null,
    password: false,
    google: false,
  });
});

test("says when Microsoft does not answer", async () => {
  global.fetch = jest.fn(() => Promise.reject(new TypeError("no network")));
  await expect(loadProfile()).rejects.toMatchObject({ code: "sign_in_unavailable" });
  microsoft(503);
  await expect(loadProfile()).rejects.toMatchObject({ code: "sign_in_unavailable" });
});

test("takes the name apart when Microsoft has it only in one piece", async () => {
  microsoft(200, { givenName: null, surname: null, displayName: "Anna Maria Smith" });
  expect(await loadProfile()).toMatchObject({ firstName: "Anna", lastName: "Maria Smith" });
});

test.each(["unknown", "anna@gmail.com", "", "Deleted account"])("does not take %p for a name", async (displayName) => {
  microsoft(200, { displayName });
  expect(await loadProfile()).toMatchObject({ firstName: "", lastName: "" });
});

test("the reason for a refusal is a code in the console, and not on the page", async () => {
  const data = { error: { code: "Authorization_RequestDenied", message: "about anna@example.com" } };
  microsoft(403, data);
  const error = await loadProfile().catch((reason: unknown) => reason);
  expect((error as Error).message).not.toMatch(/403|Microsoft|Authorization/);
  expect(warn.mock.calls).toEqual([["The profile was refused: 403 Authorization_RequestDenied"]]);
});

test("says when Microsoft refuses, or the user has to sign in again", async () => {
  microsoft(403);
  await expect(loadProfile()).rejects.toMatchObject({ code: "no_profile" });
  setProfileSource(() => Promise.resolve(null));
  const asked = microsoft(200, ME);
  await expect(loadProfile()).rejects.toMatchObject({ code: "no_profile" });
  expect(asked).not.toHaveBeenCalled();
});

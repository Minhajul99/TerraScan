import {
  clearAccount,
  loadProfile,
  nameIsMissing,
  resetProfile,
  saveNames,
  setProfileSource,
} from "./profile";

const ME = {
  givenName: "Anna",
  surname: "Smith",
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
  await saveNames({ firstName: " Ann ", lastName: "Smith-Jones" });
  const [url, options] = saved.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe("https://graph.microsoft.com/v1.0/me");
  expect(options.method).toBe("PATCH");
  expect(JSON.parse(options.body as string)).toEqual({
    givenName: "Ann",
    surname: "Smith-Jones",
    displayName: "Ann Smith-Jones",
  }); // Microsoft refuses all of it when it has another city, state or country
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

test("both names become the display name when Microsoft has none", async () => {
  const asked = microsoft(200, { ...ME, displayName: "unknown" });
  expect(await loadProfile()).toMatchObject({ firstName: "Anna", lastName: "Smith" });
  await Promise.resolve(); // the change is sent without waiting for it
  expect(asked).toHaveBeenCalledTimes(2);
  const [url, options] = asked.mock.calls[1] as unknown as [string, RequestInit];
  expect(url).toBe("https://graph.microsoft.com/v1.0/me");
  expect(options.method).toBe("PATCH");
  expect(JSON.parse(options.body as string)).toEqual({ displayName: "Anna Smith" });
});

test.each([
  { ...ME, displayName: "Anna Smith" },
  { givenName: null, surname: null, displayName: "unknown" },
  { givenName: "Anna", surname: null, displayName: "unknown" },
])("leaves the display name alone in %j", async (me) => {
  const asked = microsoft(200, me);
  await loadProfile();
  await Promise.resolve();
  expect(asked).toHaveBeenCalledTimes(1);
});

test("the profile opens when Microsoft refuses the display name", async () => {
  const asked = jest.fn((_url: string, options: RequestInit) => {
    const ok = options.method !== "PATCH";
    const me = { ...ME, displayName: "unknown" };
    return Promise.resolve({ ok, status: ok ? 200 : 403, json: () => Promise.resolve(me) });
  });
  global.fetch = asked as unknown as typeof fetch;
  expect(await loadProfile()).toMatchObject({ firstName: "Anna" });
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(asked).toHaveBeenCalledTimes(2);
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
  await expect(loadProfile()).rejects.toMatchObject({ code: "signed_out" });
  expect(asked).not.toHaveBeenCalled();
});

test("waits for Microsoft when the account is only seconds old", async () => {
  jest.useFakeTimers();
  try {
    const answers = [{ status: 404 }, { status: 404 }, { status: 200 }];
    const asked = jest.fn(() => {
      const { status } = answers.shift() ?? { status: 500 };
      return Promise.resolve({ ok: status === 200, status, json: () => Promise.resolve(ME) });
    });
    global.fetch = asked as unknown as typeof fetch;
    const profile = loadProfile([1000, 2000, 4000]);
    await jest.advanceTimersByTimeAsync(999);
    expect(asked).toHaveBeenCalledTimes(1);
    await jest.advanceTimersByTimeAsync(2001);
    await expect(profile).resolves.toMatchObject({ firstName: "Anna" });
    expect(asked).toHaveBeenCalledTimes(3);
  } finally {
    jest.useRealTimers();
  }
});

test("does not wait for ever, and not at all when the sign-in has ended", async () => {
  const asked = microsoft(404);
  await expect(loadProfile([1, 1])).rejects.toMatchObject({ code: "no_profile" });
  expect(asked).toHaveBeenCalledTimes(3);
  const token = jest.fn(() => Promise.resolve(null));
  setProfileSource(token);
  await expect(loadProfile([1, 1])).rejects.toMatchObject({ code: "signed_out" });
  expect(token).toHaveBeenCalledTimes(1);
});

import { signInSettings } from "./settings";

const all = {
  VITE_AUTH_AUTHORITY: "https://terrascan.ciamlogin.com/1111",
  VITE_AUTH_CLIENT_ID: "web",
  VITE_AUTH_SCOPE: "api://api/access",
};

test("reads where people sign in", () => {
  expect(signInSettings(all)).toEqual({
    authority: "https://terrascan.ciamlogin.com/1111",
    clientId: "web",
    scope: "api://api/access",
  });
});

test("is off when nothing is set", () => {
  expect(signInSettings({})).toBeNull();
  expect(signInSettings({ VITE_AUTH_AUTHORITY: "", VITE_AUTH_CLIENT_ID: "", VITE_AUTH_SCOPE: "" })).toBeNull();
});

test.each(Object.keys(all))("refuses a sign-in without %s", (name) => {
  expect(() => signInSettings({ ...all, [name]: undefined })).toThrow(name);
});

test.each(["http://terrascan.ciamlogin.com/1111", "terrascan.ciamlogin.com"])(
  "refuses an address that is not https: %s",
  (authority) => {
    expect(() => signInSettings({ ...all, VITE_AUTH_AUTHORITY: authority })).toThrow("https");
  },
);

import { expect, type Page, test } from "@playwright/test";

import { SIGN_IN, SIGN_IN_URL } from "./addresses";

// Signing in with the real library of Microsoft, in the built app with its security policy. The
// service of Microsoft and our API are stand-ins, so this needs no account and no other service.
test.use({ baseURL: SIGN_IN_URL });

const TENANT = new URL(SIGN_IN.VITE_AUTH_AUTHORITY);
const ISSUER = `https://${TENANT.pathname.slice(1)}.ciamlogin.com${TENANT.pathname}/v2.0`;
const JOB = "/#job=3f2b8c1e-0000-4000-8000-00000000abcd";
const SCREENS = [
  { width: 320, height: 568 },
  { width: 390, height: 844 },
  { width: 844, height: 390 },
  { width: 568, height: 320 },
  { width: 768, height: 1024 },
  { width: 1024, height: 768 },
  { width: 1366, height: 768 },
  { width: 2560, height: 1440 },
];

const base64 = (data: object) => Buffer.from(JSON.stringify(data)).toString("base64url");

interface Service {
  /** The questions that arrived at the sign-in page. */
  asked: URLSearchParams[];
  /** What the web app sent to get a token. */
  exchanged: URLSearchParams[];
  /** The tokens that our API got. */
  tokens: (string | undefined)[];
  /** Requests to our API without a token. */
  open: string[];
  /** false: no token can be renewed any more. */
  renews: boolean;
  /** What our API answers. */
  accepts: boolean;
  /** Seconds until a token ends. */
  lasts: number;
  /** What Microsoft knows about the user. */
  me: Record<string, unknown>;
  /** How often our API was asked to delete the account. */
  deleted: number;
  /** How often Microsoft still refuses the profile of a new account. */
  tooEarly: number;
  /** What our API knows about the user. */
  extras: Record<"birthday" | "phone" | "city" | "state" | "country" | "picture", string | null>;
}

const ANNA = {
  givenName: "Anna",
  surname: "Smith",
  mail: null,
  identities: [{ signInType: "emailAddress", issuer: "x", issuerAssignedId: "anna@example.com" }],
};

async function standIn(page: Page): Promise<Service> {
  const service: Service = {
    asked: [],
    exchanged: [],
    tokens: [],
    open: [],
    renews: true,
    accepts: true,
    lasts: 3600,
    me: { ...ANNA },
    deleted: 0,
    tooEarly: 0,
    extras: { birthday: null, phone: null, city: null, state: null, country: null, picture: null },
  };
  const cors = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*" };
  let nonce = "";

  await page.route(/^https:\/\//, (route) => route.abort()); // no other server
  await page.route(/^https:\/\/[^/]*ciamlogin\.com\//, async (route) => {
    const url = new URL(route.request().url());
    const at = `${TENANT.href}/oauth2/v2.0`;
    if (url.pathname.endsWith("/openid-configuration")) {
      await route.fulfill({
        headers: cors,
        json: {
          issuer: ISSUER,
          authorization_endpoint: `${at}/authorize`,
          token_endpoint: `${at}/token`,
          end_session_endpoint: `${at}/logout`,
          jwks_uri: `${TENANT.href}/discovery/v2.0/keys`,
        },
      });
    } else if (url.pathname.endsWith("/authorize")) {
      const question = url.searchParams;
      service.asked.push(question);
      nonce = question.get("nonce") ?? "";
      const back = (answer: Record<string, string>) =>
        `${question.get("redirect_uri") ?? ""}/#${new URLSearchParams({ ...answer, state: question.get("state") ?? "" }).toString()}`;
      const link = (href: string, name: string) => `<a href="${href.replaceAll("&", "&amp;")}">${name}</a>`;
      await route.fulfill({
        contentType: "text/html",
        body: `<h1>Microsoft</h1>${link(back({ code: "one-time" }), "Continue")}
          ${link(back({ error: "access_denied", error_description: "AADB2C90091" }), "Cancel")}`,
      });
    } else if (url.pathname.endsWith("/token")) {
      const sent = new URLSearchParams(route.request().postData() ?? "");
      service.exchanged.push(sent);
      if (sent.get("grant_type") === "refresh_token" && !service.renews) {
        await route.fulfill({
          status: 400,
          headers: cors,
          json: { error: "invalid_grant", error_description: "AADSTS700084", error_codes: [700084] },
        });
        return;
      }
      const now = Math.floor(Date.now() / 1000);
      const id = { iss: ISSUER, aud: SIGN_IN.VITE_AUTH_CLIENT_ID, sub: "s", oid: "o", tid: TENANT.pathname.slice(1), nonce, iat: now, exp: now + 3600, ver: "2.0" };
      await route.fulfill({
        headers: cors,
        json: {
          token_type: "Bearer",
          scope: sent.get("scope"), // a token is for one service only
          expires_in: service.lasts,
          access_token: `token-${String(service.exchanged.length)}`,
          refresh_token: "renew",
          refresh_token_expires_in: 86400,
          id_token: `${base64({ alg: "RS256", typ: "JWT" })}.${base64(id)}.x`,
          client_info: base64({ uid: "o", utid: TENANT.pathname.slice(1) }),
        },
      });
    } else if (url.pathname.endsWith("/logout")) {
      await route.fulfill({ contentType: "text/html", body: "<h1>Signed out</h1>" });
    } else {
      await route.abort();
    }
  });

  await page.route(/^https:\/\/graph\.microsoft\.com\/v1\.0\/me(\?|$)/, async (route) => {
    const sent = route.request();
    if (sent.method() === "PATCH") {
      const change = sent.postDataJSON() as Record<string, unknown>;
      const place = ["city", "state", "country"].some((key) => key in change && change[key] !== service.me[key]);
      if (place) {
        // As the real one does, although its documentation says something else.
        await route.fulfill({ status: 403, headers: cors, json: { error: { code: "Authorization_RequestDenied" } } });
        return;
      }
      Object.assign(service.me, change);
    }
    if (sent.method() === "GET" && service.tooEarly-- > 0) {
      await route.fulfill({ status: 404, headers: cors, json: { error: { code: "Request_ResourceNotFound" } } });
    } else if (sent.method() === "GET") await route.fulfill({ headers: cors, json: service.me });
    else await route.fulfill({ status: 204, headers: { ...cors, "Access-Control-Allow-Headers": "authorization, content-type" } });
  });

  await page.route(/\/api\/v1\//, async (route) => {
    const { authorization } = route.request().headers();
    const path = new URL(route.request().url()).pathname;
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: cors });
      return;
    }
    service.tokens.push(authorization);
    if (!authorization) service.open.push(path);
    const refused = !authorization || !service.accepts;
    if (!refused && path.endsWith("/account/delete")) {
      service.deleted += 1;
      await route.fulfill({ status: 204, headers: cors });
      return;
    }
    if (!refused && path.includes("/profile")) {
      const sent = route.request();
      if (sent.method() === "POST") {
        const { jpeg, ...details } = sent.postDataJSON() as { jpeg?: string | null };
        Object.assign(service.extras, details);
        if (jpeg !== undefined) service.extras.picture = jpeg && `data:image/jpeg;base64,${jpeg}`;
      }
      await route.fulfill({ headers: cors, json: service.extras });
      return;
    }
    const json = refused
      ? { error: { code: "unauthorised", message: "Sign in to use this." } }
      : path.endsWith("/fires")
        ? { type: "FeatureCollection", features: [], truncated: false }
        : { error: { code: "not_found", message: "There is no such job." } };
    const status = refused ? 401 : path.endsWith("/fires") ? 200 : 404;
    await route.fulfill({ status, headers: cors, json });
  });
  return service;
}

/** What the security policy of the page blocked. */
function blocked(page: Page): string[] {
  const found: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) found.push(message.text());
  });
  page.on("pageerror", (error) => found.push(error.message));
  return found;
}

const header = (page: Page) => page.getByRole("banner");
const openMenu = (page: Page) => header(page).getByRole("button", { name: "Your account" }).click();
const signIn = async (page: Page) => {
  await header(page).getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Continue" }).click();
};

test("a visitor sees the options, and our API hears nothing", async ({ page }) => {
  const wrong = blocked(page);
  const service = await standIn(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "See what a wildfire burned" })).toBeVisible();
  await page.getByText("Find buildings and roads").click();
  await expect(page.getByText(/likely affected/)).toBeVisible();
  await page.waitForTimeout(1000);
  expect(service.tokens).toEqual([]);
  expect(await page.context().cookies()).toEqual([]);
  expect(wrong).toEqual([]);
});

test("signs in, asks with the token, stays signed in, and signs out", async ({ page }) => {
  const wrong = blocked(page);
  const service = await standIn(page);
  await page.goto("/");
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Choose a fire" })).toBeVisible();
  await expect(page.getByText(/No known fires/)).toBeVisible();
  expect(service.asked[0]?.get("code_challenge_method")).toBe("S256");
  expect(service.asked[0]?.get("scope")).toContain(SIGN_IN.VITE_AUTH_SCOPE);
  expect(service.exchanged[0]?.get("code_verifier")).toBeTruthy();
  expect(service.exchanged[0]?.has("client_secret")).toBe(false);
  expect(new Set(service.tokens)).toEqual(new Set(["Bearer token-1"]));
  expect(page.url()).toBe(`${SIGN_IN_URL}/`); // no code and no token in the address
  expect(await page.evaluate(() => Object.keys(window.localStorage).filter((key) => /token/i.test(key)))).toEqual([]);
  expect(await page.context().cookies()).toEqual([]);

  await page.reload();
  await expect(page.getByText(/No known fires/)).toBeVisible();
  expect(service.asked).toHaveLength(1);

  await openMenu(page);
  await header(page).getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Signed out" })).toBeVisible();
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Create a free account" })).toBeVisible();
  expect(service.open).toEqual([]);
  expect(wrong).toEqual([]);
});

test("makes an account from the page of a job, and comes back to it", async ({ page }) => {
  const service = await standIn(page);
  await page.goto(JOB);
  await page.getByRole("button", { name: "Create a free account" }).click();
  await page.getByRole("link", { name: "Continue" }).click();
  await expect(page.getByText("There is no such job.")).toBeVisible();
  expect(service.asked[0]?.get("prompt")).toBe("create");
  expect(page.url()).toBe(SIGN_IN_URL + JOB);
});

test("goes back to the options after Cancel, and can try again", async ({ page }) => {
  await standIn(page);
  await page.goto("/");
  await header(page).getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Cancel" }).click();
  await expect(page.getByRole("alert")).toContainText("did not finish");
  expect(page.url()).toBe(`${SIGN_IN_URL}/`);
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Choose a fire" })).toBeVisible();
});

test("renews a token that ends, and asks to sign in when that fails", async ({ page }) => {
  const service = await standIn(page);
  service.lasts = 1; // the library renews a token five minutes before its end, so always
  await page.goto("/");
  await signIn(page);
  await expect(page.getByText(/No known fires/)).toBeVisible();
  await expect.poll(() => service.exchanged.map((sent) => sent.get("grant_type"))).toContain("refresh_token");
  service.renews = false;
  await page.getByLabel("Year").selectOption("2023");
  await expect(page.getByRole("alert")).toContainText("Your sign-in has ended");
  expect(service.open).toEqual([]);
});

test("opens the profile of an account that is only seconds old", async ({ page }) => {
  const service = await standIn(page);
  service.tooEarly = 3; // after the sign-in, and twice on the profile page
  await page.goto("/");
  await signIn(page);
  await openMenu(page);
  await header(page).getByRole("link", { name: "Your profile" }).click();
  await expect(page.getByText("Opening your profile…")).toBeVisible();
  await expect(page.getByText("anna@example.com").first()).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("asks to sign in when the API refuses the token", async ({ page }) => {
  const service = await standIn(page);
  await page.goto("/");
  service.accepts = false;
  await signIn(page);
  await expect(page.getByRole("alert")).toContainText("Your sign-in has ended");
});

test("asks a new user for a name, once, and changes it on the profile page", async ({ page }) => {
  const wrong = blocked(page);
  const service = await standIn(page);
  service.me = { ...ANNA, givenName: null, surname: null };
  await page.goto("/");
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Finish your account" })).toBeVisible();
  expect(service.tokens).toEqual([]); // our API is not asked before
  await page.getByLabel("First name").fill("Anna");
  await page.getByLabel("Last name").fill("Smith");
  await page.getByRole("button", { name: "Go to the map" }).click();
  await expect(page.getByText(/No known fires/)).toBeVisible();
  expect(service.me).toMatchObject({ givenName: "Anna", surname: "Smith", displayName: "Anna Smith" });
  // The token for the profile is another one, and our API never gets it.
  expect(service.exchanged[1]?.get("scope")).toContain("https://graph.microsoft.com/User.ReadWrite");
  expect(new Set(service.tokens)).toEqual(new Set(["Bearer token-1"]));

  await openMenu(page);
  await header(page).getByRole("link", { name: "Your profile" }).click();
  await expect(page.getByText("anna@example.com").first()).toBeVisible();
  await page.getByRole("button", { name: "Edit details" }).click();
  await page.getByLabel("Last name").fill("Smith-Jones");
  await page.getByLabel("Country").fill("Canada");
  await page.getByLabel("Birthday").fill("1990-08-03");
  await page.getByLabel("Phone number").fill("call me");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByLabel("Phone number")).toBeFocused(); // the browser refuses it
  await page.getByLabel("Phone number").fill("+1 (709) 555-0100");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("status")).toHaveText("Saved.");
  expect(service.me).toMatchObject({ surname: "Smith-Jones" });
  expect(service.extras).toMatchObject({ birthday: "1990-08-03", phone: "+1 (709) 555-0100", country: "Canada", city: null });

  // A large picture gets small and square in the browser.
  const buffer = await page.screenshot();
  await page.getByLabel("Picture file").setInputFiles({ name: "me.png", mimeType: "image/png", buffer });
  const picture = page.getByRole("img", { name: "Your picture" });
  await expect(picture).toBeVisible();
  expect(await picture.evaluate((image: HTMLImageElement) => [image.naturalWidth, image.naturalHeight])).toEqual([256, 256]);
  const jpeg = Buffer.from(service.extras.picture?.split(",")[1] ?? "", "base64");
  expect(jpeg.subarray(0, 3).toString("hex")).toBe("ffd8ff");
  expect(jpeg.subarray(-2).toString("hex")).toBe("ffd9");
  expect(jpeg.length).toBeLessThan(100_000);
  await page.getByLabel("Picture file").setInputFiles({ name: "me.png", mimeType: "image/png", buffer: Buffer.from("no") });
  await expect(page.getByRole("alert")).toContainText("cannot be used");

  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("heading", { name: "Microsoft" })).toBeVisible();
  expect(service.asked[1]?.get("prompt")).toBe("login");
  expect(service.asked[1]?.get("login_hint")).toBe("anna@example.com");
  await page.getByRole("link", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Your profile" })).toBeVisible();
  expect(wrong).toEqual([]);
});

test("deletes an account, and says so", async ({ page }) => {
  const wrong = blocked(page);
  const service = await standIn(page);
  service.me = { ...ANNA, city: "St. John's", state: "NL", country: "Canada" }; // from an older sign-up page
  await page.goto("/");
  await signIn(page);
  await openMenu(page);
  await header(page).getByRole("link", { name: "Your profile" }).click();
  await page.getByRole("button", { name: "Delete account" }).click();
  await page.getByLabel(/I understand/).check();
  await page.getByRole("button", { name: "Delete my account" }).click();
  await expect(page.getByRole("heading", { name: "Signed out" })).toBeVisible();
  expect(service.deleted).toBe(1);
  expect(service.me).toMatchObject({ givenName: null, surname: null, displayName: "Deleted account" });
  await page.goto("/");
  await expect(page.getByRole("alert")).toHaveText("Your account is deleted.");
  // The same person again is a new user.
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Finish your account" })).toBeVisible();
  await expect(page.getByLabel("First name")).toHaveValue("");
  expect(wrong).toEqual([]);
});

for (const { width, height } of SCREENS) {
  test(`fits a screen of ${String(width)} x ${String(height)}`, async ({ page }, info) => {
    await page.setViewportSize({ width, height });
    const service = await standIn(page);
    service.me = { ...ANNA, surname: null };
    const fits = async () => {
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      const inside = header(page).locator("h1, .help, .to-maps, .sign-in, .account-button, .steps");
      const boxes = [];
      for (const part of await inside.all()) {
        const box = (await part.isVisible()) ? await part.boundingBox() : null;
        if (box) boxes.push(box);
      }
      boxes.sort((a, b) => a.x - b.x);
      for (const [i, box] of boxes.entries()) {
        const next = boxes[i + 1];
        expect(box.x + box.width).toBeLessThanOrEqual(next ? next.x : width);
      }
    };
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "See what a wildfire burned" })).toBeVisible();
    await fits();
    await page.screenshot({ path: info.outputPath("visitor.png") });
    await page.getByText("Follow the recovery").click();
    await page.getByRole("button", { name: "Create a free account" }).click({ trial: true });
    await fits();
    await page.screenshot({ path: info.outputPath("option.png") });
    await signIn(page);
    await page.getByLabel("Last name").fill("Smith");
    await fits();
    await page.screenshot({ path: info.outputPath("finish.png") });
    await page.getByRole("button", { name: "Go to the map" }).click();
    await expect(page.getByRole("heading", { name: "Choose a fire" })).toBeVisible();
    await fits();
    await page.screenshot({ path: info.outputPath("signed-in.png") });
    await openMenu(page);
    await expect(header(page).getByRole("link", { name: "Your profile" })).toBeInViewport({ ratio: 1 });
    // Nothing of the map lies over it, also not at its edge.
    const onTop = await page.locator(".account-menu a").evaluateAll((links) =>
      links.map((link) => {
        const { right, top, height } = link.getBoundingClientRect();
        return document.elementFromPoint(right - 4, top + height / 2) === link;
      }),
    );
    expect(onTop).toEqual([true, true, true]);
    await page.screenshot({ path: info.outputPath("menu.png") });
    await header(page).getByRole("link", { name: "Your profile" }).click();
    await page.getByRole("button", { name: "Change password" }).click({ trial: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.getByRole("button", { name: "Delete account" }).click();
    await page.screenshot({ path: info.outputPath("profile.png"), fullPage: true });
    await page.getByRole("button", { name: "Edit details" }).click();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({ path: info.outputPath("edit.png"), fullPage: true });
  });
}

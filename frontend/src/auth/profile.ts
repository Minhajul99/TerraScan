import { ApiError } from "../api/client";

/**
 * The name of the user, and where they live. They are only at Microsoft: this page reads and
 * changes them there, and our API never gets them (ADR 0036).
 */
export interface Names {
  firstName: string;
  lastName: string;
}

export interface Account extends Names {
  city: string;
  state: string;
  country: string;
}

export interface Profile extends Account {
  email: string | null;
  /** The ways to sign in that this account has. Both false when Microsoft does not say. */
  password: boolean;
  google: boolean;
}

const ME = "https://graph.microsoft.com/v1.0/me";
const FIELDS = "givenName,surname,displayName,city,state,country,mail,identities";
const NO_ANSWER = "Your profile cannot be reached. Check your connection and try again.";
export const LONGEST_NAME = 64; // at Microsoft
/** The owner looks for this name, to delete the sign-in at Microsoft too (docs/cloud.md). */
const DELETED = "Deleted account";
const NO_NAMES = new Set(["unknown", DELETED]);

/** The reason is a code of Microsoft. It is only for a developer, in the console of the browser. */
export function refused(reason: string): ApiError {
  console.warn(`The profile was refused: ${reason}`);
  return new ApiError(
    "no_profile",
    "That did not work. Try again, or sign out and sign in again.",
  );
}

type GetToken = () => Promise<string | null>;

let getToken: GetToken = () => Promise.resolve(null);
let known: Profile | null = null;

/** Where tokens for Microsoft come from. They are not the ones for our API. */
export function setProfileSource(source: GetToken): void {
  getToken = source;
}

async function ask(url: string, change?: object): Promise<Response> {
  let answer: Response;
  try {
    const token = await getToken();
    if (token === null) throw refused("signed out");
    const Authorization = `Bearer ${token}`;
    answer = await fetch(
      url,
      change
        ? {
            method: "PATCH",
            headers: { Authorization, "Content-Type": "application/json" },
            body: JSON.stringify(change),
          }
        : { headers: { Authorization } },
    );
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError("sign_in_unavailable", NO_ANSWER);
  }
  if (answer.ok) return answer;
  const temporary = answer.status >= 500 || answer.status === 429;
  if (temporary) throw new ApiError("sign_in_unavailable", NO_ANSWER);
  throw refused(`${String(answer.status)} ${await codeOf(answer)}`.trim());
}

/** Only the code. The rest of the answer can have personal details. */
async function codeOf(answer: Response): Promise<string> {
  try {
    const { error } = (await answer.json()) as { error?: { code?: unknown } };
    return text(error?.code).replace(/\W/g, "").slice(0, 60);
  } catch {
    return "";
  }
}

const text = (value: unknown) => (typeof value === "string" ? value.trim() : "");

/** Microsoft can have the name of a Google user only in one piece. */
function namesOf(me: Record<string, unknown>): Names {
  const names = { firstName: text(me.givenName), lastName: text(me.surname) };
  const whole = text(me.displayName);
  if (names.firstName || names.lastName || NO_NAMES.has(whole) || whole.includes("@")) return names;
  const [firstName = "", ...rest] = whole.split(/\s+/);
  return { firstName, lastName: rest.join(" ") };
}

function read(me: Record<string, unknown>): Profile {
  const ways = (Array.isArray(me.identities) ? me.identities : []) as Record<string, unknown>[];
  const local = ways.find((way) => way.signInType === "emailAddress");
  return {
    ...namesOf(me),
    city: text(me.city),
    state: text(me.state),
    country: text(me.country),
    email: text(local?.issuerAssignedId) || text(me.mail) || null,
    password: local !== undefined,
    // google.com, accounts.google.com or https://accounts.google.com
    google: ways.some((way) => /(^|[/.])google\.com$/.test(text(way.issuer))),
  };
}

export async function loadProfile(): Promise<Profile> {
  if (known) return known;
  const answer = await ask(`${ME}?$select=${FIELDS}`);
  known = read((await answer.json()) as Record<string, unknown>);
  return known;
}

export async function saveAccount(account: Account): Promise<void> {
  const [firstName, lastName] = [account.firstName.trim(), account.lastName.trim()];
  const [city, state, country] = [account.city.trim(), account.state.trim(), account.country.trim()];
  await ask(ME, {
    givenName: firstName,
    surname: lastName,
    displayName: `${firstName} ${lastName}`,
    city: city || null, // null removes it
    state: state || null,
    country: country || null,
  });
  // Microsoft can give the old values for some seconds more.
  if (known) known = { ...known, firstName, lastName, city, state, country };
}

/** Users cannot delete their sign-in at Microsoft, but they can empty it (ADR 0043). */
export async function clearAccount(): Promise<void> {
  const nothing = { givenName: null, surname: null, city: null, state: null, country: null };
  await ask(ME, { ...nothing, displayName: DELETED });
  known = null;
}

export function nameIsMissing({ firstName, lastName }: Names): boolean {
  return firstName.trim() === "" || lastName.trim() === "";
}

const CHECKED = "terrascan-named";
const PATIENCE_MS = 4000;

/** The profile when a name is missing. Asked once after a sign-in, and nobody waits long for it. */
export async function unnamedProfile(): Promise<Profile | null> {
  if (window.sessionStorage.getItem(CHECKED)) return null;
  let timer: number | undefined;
  const patience = new Promise<null>((resolve) => {
    timer = window.setTimeout(() => {
      resolve(null);
    }, PATIENCE_MS);
  });
  try {
    const profile = await Promise.race([loadProfile(), patience]);
    if (!profile) return null;
    if (nameIsMissing(profile)) return profile;
    window.sessionStorage.setItem(CHECKED, "yes");
    return null;
  } catch {
    return null; // the names are not worth keeping somebody from the map
  } finally {
    window.clearTimeout(timer);
  }
}

/** Another person may sign in next in this tab. */
export function forgetProfile(): void {
  known = null;
  window.sessionStorage.removeItem(CHECKED);
}

/** For tests: as if the page was just loaded. */
export function resetProfile(): void {
  known = null;
  getToken = () => Promise.resolve(null);
}

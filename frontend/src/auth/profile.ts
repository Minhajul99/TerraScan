import { ApiError } from "../api/client";

/**
 * The name of the user. It is only at Microsoft: this page reads and changes it there, and our
 * API never gets it (ADR 0036). Microsoft refuses changes to the city, state and country, so
 * these are with the other details in our database (ADR 0037).
 */
export interface Names {
  firstName: string;
  lastName: string;
}

export interface Profile extends Names {
  email: string | null;
  /** The ways to sign in that this account has. Both false when Microsoft does not say. */
  password: boolean;
  google: boolean;
}

const ME = "https://graph.microsoft.com/v1.0/me";
const FIELDS = "givenName,surname,displayName,mail,identities";
const NO_ANSWER = "Your profile cannot be reached. Check your connection and try again.";
export const LONGEST_NAME = 64; // at Microsoft
/** The owner looks for this name, to delete the sign-in at Microsoft too (docs/cloud.md). */
const DELETED = "Deleted account";
/** What Microsoft writes when its sign-up page does not ask for a display name. */
const UNKNOWN = "unknown";
const NO_NAMES = new Set([UNKNOWN, DELETED]);

/** The reason is a code of Microsoft. It is only for a developer, in the console of the browser. */
export function refused(reason: string, code = "no_profile"): ApiError {
  console.warn(`The profile was refused: ${reason}`);
  return new ApiError(
    code,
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
    if (token === null) throw refused("signed out", "signed_out");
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
    email: text(local?.issuerAssignedId) || text(me.mail) || null,
    password: local !== undefined,
    // google.com, accounts.google.com or https://accounts.google.com
    google: ways.some((way) => /(^|[/.])google\.com$/.test(text(way.issuer))),
  };
}

/** Microsoft refuses the profile of an account that is only seconds old. */
export const NEW_ACCOUNT_WAITS_MS = [1000, 2000, 4000, 8000];

/** After a refusal it asks again after each of these waits. */
export async function loadProfile(waits: readonly number[] = []): Promise<Profile> {
  if (known) return known;
  try {
    const answer = await ask(`${ME}?$select=${FIELDS}`);
    const me = (await answer.json()) as Record<string, unknown>;
    known = read(me);
    if (text(me.displayName) === UNKNOWN && !nameIsMissing(known)) void nameInEntra(known);
    return known;
  } catch (error) {
    const [wait, ...later] = waits;
    const tooEarly = error instanceof ApiError && error.code === "no_profile";
    if (wait === undefined || !tooEarly) throw error;
    await new Promise((resolve) => window.setTimeout(resolve, wait));
    return loadProfile(later);
  }
}

/** Both names are the display name, which the owner sees in the list of users. */
async function nameInEntra({ firstName, lastName }: Names): Promise<void> {
  try {
    await ask(ME, { displayName: `${firstName} ${lastName}` });
  } catch {
    // Only the owner sees it, and the next sign-in tries again.
  }
}

export async function saveNames(names: Names): Promise<void> {
  const [firstName, lastName] = [names.firstName.trim(), names.lastName.trim()];
  await ask(ME, {
    givenName: firstName,
    surname: lastName,
    displayName: `${firstName} ${lastName}`,
  });
  // Microsoft can give the old values for some seconds more.
  if (known) known = { ...known, firstName, lastName };
}

/** Users cannot delete their sign-in at Microsoft, but they can empty their name (ADR 0043). */
export async function clearAccount(): Promise<void> {
  await ask(ME, { givenName: null, surname: null, displayName: DELETED });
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

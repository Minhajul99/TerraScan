import { useSyncExternalStore } from "react";

import { ApiError } from "../api/client";
import { setTokenSource } from "../api/token";
import { keepPlace, returnToPlace } from "./place";
import { forgetProfile, type Profile, setProfileSource, unnamedProfile } from "./profile";

/** Why the user goes to the sign-in page. A password is changed there too. */
export type Reason = "sign-in" | "sign-up" | "password";

/** The service that knows who the user is. */
export interface Identity {
  /** Finish a sign-in that was under way. true when somebody is signed in. */
  start: () => Promise<boolean>;
  /** A token that is valid now. null when the user has to sign in again. */
  token: () => Promise<string | null>;
  /** The same for reading and changing the profile, which is kept by the service itself. */
  profileToken: () => Promise<string | null>;
  /** Leave for the page of the service, and come back later. */
  signIn: (how: Reason, email?: string) => Promise<void>;
  signOut: () => Promise<void>;
}

export type Session =
  | { state: "off" } // only with a local API that has AUTH_DISABLED
  | { state: "starting" }
  | { state: "out"; notice: string | null }
  | { state: "unnamed"; profile: Profile } // signed in, but the name is not complete
  | { state: "in" };

const OFF: Session = { state: "off" };
const GONE = "terrascan-deleted";
const NO_ANSWER = "The sign-in service does not answer. Check your connection and try again.";

let session: Session = OFF;
let identity: Identity | null = null;
let leaving = false;
const listeners = new Set<() => void>();

function change(next: Session): void {
  session = next;
  for (const listener of listeners) listener();
}

export function getSession(): Session {
  return session;
}

/** Who may see what is decided by the API. This only chooses which page to show. */
export function useSession(): Session {
  return useSyncExternalStore((listener) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  }, getSession);
}

function ended(): void {
  if (session.state !== "in") return;
  change({ state: "out", notice: "Your sign-in has ended. Sign in again to go on." });
}

export async function startSession(service: Identity): Promise<void> {
  identity = service;
  change({ state: "starting" });
  setTokenSource(async () => {
    let token: string | null;
    try {
      token = await service.token();
    } catch {
      throw new ApiError("sign_in_unavailable", NO_ANSWER);
    }
    if (token === null) {
      ended();
      throw new ApiError("unauthorised", "Sign in to use this.");
    }
    return token;
  }, ended);
  setProfileSource(service.profileToken);
  const gone = window.sessionStorage.getItem(GONE) !== null;
  window.sessionStorage.removeItem(GONE);
  let next: Session;
  try {
    next = (await service.start())
      ? await arrived()
      : { state: "out", notice: gone ? "Your account is deleted." : null };
  } catch {
    // Also when the user pressed Cancel. The reason is for Microsoft's own page to give.
    next = { state: "out", notice: "The sign-in did not finish. You can try again." };
  }
  returnToPlace();
  change(next);
}

async function arrived(): Promise<Session> {
  const profile = await unnamedProfile();
  return profile ? { state: "unnamed", profile } : { state: "in" };
}

/** The user has given their name. */
export function named(): void {
  change({ state: "in" });
}

/** Go to the sign-in page. After it the user is back where they are now. */
export function signIn(how: Reason = "sign-in", email?: string): void {
  if (!identity || leaving) return;
  leaving = true;
  keepPlace();
  forgetProfile();
  identity.signIn(how, email).catch(() => {
    leaving = false;
    change({ state: "out", notice: NO_ANSWER });
  });
}

export function signOut(): void {
  forgetProfile();
  identity?.signOut().catch(() => {
    change({ state: "out", notice: null });
  });
}

/** After the account was deleted. The page of Microsoft comes in between, so remember why. */
export function signOutForGood(): void {
  window.sessionStorage.setItem(GONE, "yes");
  signOut();
}

/** For tests: as if the page was just loaded. */
export function resetSession(): void {
  identity = null;
  leaving = false;
  setTokenSource(null);
  change(OFF);
}

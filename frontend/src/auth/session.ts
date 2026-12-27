import { useSyncExternalStore } from "react";

import { ApiError } from "../api/client";
import { setTokenSource } from "../api/token";
import { keepPlace, returnToPlace } from "./place";

/** The service that knows who the user is. */
export interface Identity {
  /** Finish a sign-in that was under way. true when somebody is signed in. */
  start: () => Promise<boolean>;
  /** A token that is valid now. null when the user has to sign in again. */
  token: () => Promise<string | null>;
  /** Leave for the page of the service, and come back later. */
  signIn: (how: "sign-in" | "sign-up") => Promise<void>;
  signOut: () => Promise<void>;
}

export type Session =
  | { state: "off" } // only with a local API that has AUTH_DISABLED
  | { state: "starting" }
  | { state: "out"; notice: string | null }
  | { state: "in" };

const OFF: Session = { state: "off" };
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
  let next: Session;
  try {
    next = (await service.start()) ? { state: "in" } : { state: "out", notice: null };
  } catch {
    // Also when the user pressed Cancel. The reason is for Microsoft's own page to give.
    next = { state: "out", notice: "The sign-in did not finish. You can try again." };
  }
  returnToPlace();
  change(next);
}

/** Go to the sign-in page. After it the user is back where they are now. */
export function signIn(how: "sign-in" | "sign-up" = "sign-in"): void {
  if (!identity || leaving) return;
  leaving = true;
  keepPlace();
  identity.signIn(how).catch(() => {
    leaving = false;
    change({ state: "out", notice: NO_ANSWER });
  });
}

export function signOut(): void {
  identity?.signOut().catch(() => {
    change({ state: "out", notice: null });
  });
}

/** For tests: as if the page was just loaded. */
export function resetSession(): void {
  identity = null;
  leaving = false;
  setTokenSource(null);
  change(OFF);
}

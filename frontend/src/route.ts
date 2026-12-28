import { useSyncExternalStore } from "react";

/** What the address shows. A job id is not a secret: the API gives a job only to its owner. */
export type Route =
  | { page: "home" }
  | { page: "credits" }
  | { page: "profile" }
  | { page: "maps" }
  | { page: "job"; id: string; title: string };

const JOB = /^#job=([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$/;
const HOME: Route = { page: "home" };
const PAGES: Record<string, Route> = {
  "#credits": { page: "credits" },
  "#profile": { page: "profile" },
  "#maps": { page: "maps" },
};
export const UNNAMED = "Your burn map";

let known: { hash: string; state: unknown; route: Route } | undefined;

function read(): Route {
  const { hash } = window.location;
  const state: unknown = window.history.state;
  if (known?.hash !== hash || known.state !== state) {
    const id = JOB.exec(hash)?.[1];
    const title = (state as { title?: unknown } | null)?.title;
    const route: Route = id
      ? { page: "job", id, title: typeof title === "string" ? title : UNNAMED }
      : (PAGES[hash] ?? HOME);
    known = { hash, state, route };
  }
  return known.route;
}

function listen(changed: () => void): () => void {
  window.addEventListener("popstate", changed);
  return () => {
    window.removeEventListener("popstate", changed);
  };
}

export function useRoute(): Route {
  return useSyncExternalStore(listen, read);
}

function go(hash: string, state: unknown): void {
  window.history.pushState(state, "", hash || window.location.pathname);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function goHome(): void {
  go("", null);
}

/** The title stays with the page when it is loaded again. */
export function goToJob(id: string, title: string): void {
  go(`#job=${id}`, { title });
}

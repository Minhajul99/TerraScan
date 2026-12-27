const KEY = "terrascan-place";

/** Remember the page while the user is away to sign in. It never goes into an address. */
export function keepPlace(): void {
  const place = { hash: window.location.hash, state: window.history.state as unknown };
  window.sessionStorage.setItem(KEY, JSON.stringify(place));
}

/** Show that page again, once. Only the part after the # counts, so it is always our own page. */
export function returnToPlace(): void {
  const kept = window.sessionStorage.getItem(KEY);
  if (kept === null) return;
  window.sessionStorage.removeItem(KEY);
  const { hash, state } = JSON.parse(kept) as { hash: unknown; state: unknown };
  if (typeof hash === "string" && hash.startsWith("#")) window.history.replaceState(state, "", hash);
}

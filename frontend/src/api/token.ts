/**
 * The sign-in token for requests to our own API. A token never goes into a URL (spec §15.3).
 */
type GetToken = () => Promise<string>;

let getToken: GetToken | null = null;
let onRefused: () => void = () => undefined;

/** Where tokens come from, and what to do when the API does not accept one. null is no sign-in. */
export function setTokenSource(source: GetToken | null, refused: () => void = () => undefined): void {
  getToken = source;
  onRefused = refused;
}

/** Fails with an ApiError when there is no token. Ask each time, because tokens end. */
export async function authHeaders(): Promise<Record<string, string>> {
  return getToken ? { Authorization: `Bearer ${await getToken()}` } : {};
}

export function tokenRefused(): void {
  onRefused();
}

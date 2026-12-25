/**
 * The sign-in token for requests to our own API. Sign-in itself comes with the cloud version
 * (T-8.4), so until then there is none. A token never goes into a URL (spec §15.3).
 */
type GetToken = () => string | null;

let getToken: GetToken = () => null;

export function setTokenSource(source: GetToken): void {
  getToken = source;
}

export function authHeaders(): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

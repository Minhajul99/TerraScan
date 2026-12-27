export interface SignInSettings {
  /** The address of the Entra External ID tenant. */
  authority: string;
  /** The web app in that tenant. */
  clientId: string;
  /** The permission to use our API. */
  scope: string;
}

type Env = Partial<
  Record<"VITE_AUTH_AUTHORITY" | "VITE_AUTH_CLIENT_ID" | "VITE_AUTH_SCOPE", string | undefined>
>;

/**
 * Where people sign in. None of these values is a secret. Without any of them there is no
 * sign-in, for a local API with AUTH_DISABLED. Every other API refuses such a web app.
 */
export function signInSettings(env: Env): SignInSettings | null {
  const { VITE_AUTH_AUTHORITY, VITE_AUTH_CLIENT_ID, VITE_AUTH_SCOPE } = env;
  const all = { VITE_AUTH_AUTHORITY, VITE_AUTH_CLIENT_ID, VITE_AUTH_SCOPE };
  const missing = Object.entries(all).flatMap(([name, value]) => (value ? [] : [name]));
  if (missing.length === Object.keys(all).length) return null;
  if (!VITE_AUTH_AUTHORITY || !VITE_AUTH_CLIENT_ID || !VITE_AUTH_SCOPE) {
    throw new Error(`sign-in also needs ${missing.join(" and ")}`);
  }
  if (!VITE_AUTH_AUTHORITY.startsWith("https://")) {
    throw new Error("VITE_AUTH_AUTHORITY must start with https://");
  }
  return { authority: VITE_AUTH_AUTHORITY, clientId: VITE_AUTH_CLIENT_ID, scope: VITE_AUTH_SCOPE };
}

import {
  AuthError,
  BrowserCacheLocation,
  CacheLookupPolicy,
  InteractionRequiredAuthError,
  PromptValue,
  PublicClientApplication,
} from "@azure/msal-browser";

import { refused } from "./profile";
import type { Identity, Reason } from "./session";
import type { SignInSettings } from "./settings";

const PROMPT: Record<Reason, { prompt?: string }> = {
  "sign-in": {},
  "sign-up": { prompt: PromptValue.CREATE },
  password: { prompt: PromptValue.LOGIN }, // show the page, although the user is signed in
};

/**
 * Sign-in on the page of Microsoft Entra External ID (ADR 0034). Passwords never come here.
 * The library uses the authorisation code flow with PKCE, so there is no client secret.
 */
export function microsoft({ authority, clientId, scope }: SignInSettings): Identity {
  const home = window.location.origin;
  const app = new PublicClientApplication({
    auth: {
      clientId,
      authority,
      knownAuthorities: [new URL(authority).host],
      redirectUri: home,
      postLogoutRedirectUri: home,
    },
    // Of this tab only, and gone when it closes.
    cache: { cacheLocation: BrowserCacheLocation.SessionStorage },
    system: { allowPlatformBroker: false },
  });
  const scopes = [scope];
  // The profile of the user who is signed in, and of nobody else (ADR 0036).
  const profileScopes = ["https://graph.microsoft.com/User.ReadWrite"];
  const account = () => app.getActiveAccount() ?? app.getAllAccounts()[0] ?? null;

  /** null when the user has to sign in again. */
  async function tokenFor(
    wanted: string[],
    onRefused: (error: AuthError) => null = () => null,
  ): Promise<string | null> {
    const who = account();
    if (!who) return null;
    try {
      // No hidden frame as a last resort: our security policy does not allow frames.
      const cacheLookupPolicy = CacheLookupPolicy.AccessTokenAndRefreshToken;
      const answer = await app.acquireTokenSilent({ scopes: wanted, account: who, cacheLookupPolicy });
      return answer.accessToken;
    } catch (error) {
      if (needsUser(error)) return onRefused(error);
      throw error;
    }
  }

  return {
    start: async () => {
      await app.initialize();
      // session.ts brings the user back to their page itself, with its title.
      const answer = await app.handleRedirectPromise({ navigateToLoginRequestUrl: false });
      if (answer) app.setActiveAccount(answer.account);
      return account() !== null;
    },
    token: () => tokenFor(scopes),
    profileToken: () =>
      tokenFor(profileScopes, (error) => {
        const number = /AADSTS\d+/.exec(error.message)?.[0];
        throw refused(number ?? error.errorCode);
      }),
    signIn: (how, email) =>
      app.loginRedirect({ scopes, ...PROMPT[how], ...(email ? { loginHint: email } : {}) }),
    signOut: () => app.logoutRedirect({ account: account() }),
  };
}

/** The permission to renew the token has ended, which it does after a day. */
function needsUser(error: unknown): error is AuthError {
  return (
    error instanceof InteractionRequiredAuthError ||
    (error instanceof AuthError && error.errorCode === "invalid_grant")
  );
}

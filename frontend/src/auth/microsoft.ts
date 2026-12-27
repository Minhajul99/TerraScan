import {
  AuthError,
  BrowserCacheLocation,
  CacheLookupPolicy,
  InteractionRequiredAuthError,
  PromptValue,
  PublicClientApplication,
} from "@azure/msal-browser";

import type { Identity } from "./session";
import type { SignInSettings } from "./settings";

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
  const account = () => app.getActiveAccount() ?? app.getAllAccounts()[0] ?? null;

  return {
    start: async () => {
      await app.initialize();
      // session.ts brings the user back to their page itself, with its title.
      const answer = await app.handleRedirectPromise({ navigateToLoginRequestUrl: false });
      if (answer) app.setActiveAccount(answer.account);
      return account() !== null;
    },
    token: async () => {
      const who = account();
      if (!who) return null;
      try {
        // No hidden frame as a last resort: our security policy does not allow frames.
        const cacheLookupPolicy = CacheLookupPolicy.AccessTokenAndRefreshToken;
        const answer = await app.acquireTokenSilent({ scopes, account: who, cacheLookupPolicy });
        return answer.accessToken;
      } catch (error) {
        if (needsUser(error)) return null;
        throw error;
      }
    },
    signIn: (how) =>
      app.loginRedirect({ scopes, ...(how === "sign-up" ? { prompt: PromptValue.CREATE } : {}) }),
    signOut: () => app.logoutRedirect({ account: account() }),
  };
}

/** The permission to renew the token has ended, which it does after a day. */
function needsUser(error: unknown): boolean {
  return (
    error instanceof InteractionRequiredAuthError ||
    (error instanceof AuthError && error.errorCode === "invalid_grant")
  );
}

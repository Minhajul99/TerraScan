# ADR 0034: Accounts and sign-in

- Status: Accepted
- Date: 2026-12-26
- Spec: §3, §12, §15.2, §15.3
- Builds on: [ADR 0013](0013-security-baseline.md), [ADR 0027](0027-results-in-the-web-app.md)
- Changed by: [ADR 0037](0037-personal-details.md): our database can also have details that a user added

## Context

The API has checked Microsoft Entra tokens since M4. The web app had no way to get one, so it worked only with `AUTH_DISABLED`. It also had to be decided who may make an account, and what somebody without one can see.

## Decision

**Who sees what**

- Without an account, a visitor sees the background map, the help, the credits and a list of what TerraScan can do. Every option on it is locked, and a click explains it.
- This page asks our API nothing. The locks are only for display. The protection is in the API, which answers 401 to every request without a valid token (§15.2). The fire list needs an account too, so ADR 0013 stays as it is.
- Anybody can make an account, with any email address and a password, or with Google. An email address is confirmed with a code.
- Because sign-up is open, the limit for all users together goes from 100 to 20 jobs in 24 hours (`TERRASCAN_JOBS_PER_DAY`). The limit of 10 for one user stays.

**How it works**

- People sign in on the page of Microsoft Entra External ID, and come back. TerraScan never sees a password. It stores only the user id that Microsoft gives.
- Google is an identity provider in Entra ([setup](https://learn.microsoft.com/en-us/entra/external-id/customers/how-to-google-federation-customers)). Its button is on Microsoft's page, so our app and API do not change: they get the same kind of token. The client secret of Google is kept only in Entra, never in our code, settings or CI.
- The web app uses Microsoft's own library, `@azure/msal-browser`, with the authorisation code flow and PKCE. There is no client secret.
- Tokens are in the session storage of the browser tab. They are never in a URL, in a log or in local storage. A new tab has to sign in again, which usually needs no password.
- Every request to our API, also for map tiles, first asks the library for a token. It renews one that is about to end. When it cannot, or when the API answers 401, the app shows the visitor page and says that the sign-in has ended.
- The page that the user was on, with its title, is kept in session storage while they sign in. Only the part after the `#` is used on return, so it cannot lead to another site.
- The content security policy allows requests to the sign-in address and nothing more. It still allows no frames, so tokens are renewed only with the refresh token. Microsoft ends that one after 24 hours, and then the user signs in again.
- `VITE_AUTH_AUTHORITY`, `VITE_AUTH_CLIENT_ID` and `VITE_AUTH_SCOPE` turn sign-in on. None is a secret. Without all three the web app has no sign-in, and only an API with `AUTH_DISABLED` accepts it. The build fails when only some of them are set.

## Alternatives considered

- **Our own sign-in form, sent to Microsoft:** it would look like the rest of the app. Rejected: passwords would pass through our page, and it needs a proxy server.
- **Our own accounts:** no dependency on Microsoft. Rejected in ADR 0013: we would have to keep passwords and send emails.
- **Only invited people:** the safest for the budget. Rejected: the owner wants people to be able to join. Turning sign-up off is one setting in Entra.
- **The fire list for everybody:** a livelier first page. Rejected: it needs an API route without a sign-in, which anybody could overload.
- **Google directly, without Entra:** one service less for Gmail users. Rejected: the API would have to trust two issuers, and people without Google would have no way in.
- **Local storage for the tokens:** one sign-in for all tabs. Rejected: they would stay on a shared computer after the browser is closed.

## Consequences

- One package more, from Microsoft. It is loaded only when sign-in is on.
- Results that were made with `AUTH_DISABLED` belong to the local user. They do not show after signing in with an account.
- It is not known yet whether one address with a password and the same address with Google give one account or two. With two, a user would not see their maps after using the other way. Check it before the app is public.
- With 20 jobs for everybody, two busy users can use up a day. Raise the limit when the cost of a job in the cloud is known (G5).
- Users must be able to delete their account and data before the app is public. [ADR 0043](0043-deleting-an-account.md) decides how.
- While the Google app has the status "Testing", only listed test users can sign in with Google. Publishing it needs a completed branding page, with a public privacy policy (T-8.11). Email with a password works for everybody.

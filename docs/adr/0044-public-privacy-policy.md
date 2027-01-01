# ADR 0044: A public privacy policy

- Status: Accepted
- Date: 2026-12-28
- Spec: §15.2
- Builds on: [ADR 0034](0034-accounts-and-sign-in.md), [ADR 0037](0037-personal-details.md), [ADR 0043](0043-deleting-an-account.md)

## Context

Only listed test users can sign in with Google while the Google app is in testing. To publish it, [Google wants](https://support.google.com/cloud/answer/15549049) the address of a home page and of a privacy policy. Both have to be open without an account, and the home page has to link to the policy.

Until now, a list on the page "Credits and privacy" said what happens with the user's data. It named nobody to write to, and it was a part of the app after a `#`.

## Decision

- The policy is a page of its own, `/privacy`. It is plain HTML without any script, built from `frontend/privacy.html`. It uses the styles of the app.
- It is the only text about privacy. The page with the credits is now called "Credits" and leads to it. The app and the account menu lead to it too, in a new tab, so that an area that is being drawn is not lost.
- It says what is kept, why, where and for how long, what comes from Google, which other companies are involved, and what a user can do.
- The responsible person is "the owner of TerraScan", with a public email address.
- The Google app is published without a logo, so Google does not have to verify it. Its page then shows a web address instead of the name TerraScan.
- Whoever changes what TerraScan keeps, sends or deletes also changes the policy and its date.

## Alternatives considered

- **A page inside the app:** the same look with less to set up. Rejected: it shows nothing when the app does not start, and its address has a `#`.
- **Keep the list next to the credits, and add a policy:** no change for the credits. Rejected: two texts would soon say different things.
- **Verification by Google:** its page would show our name and logo. Not now: we would have to prove that the website's address is ours, and that address may still change.

## Consequences

- The email address is public, on the website and in this repository. It will get unwanted mail. When it changes, change it in `frontend/privacy.html` and in the Google app.
- The policy is written to match what the app does. No lawyer has checked it.
- The policy promises to delete sign-ins within 30 days. That is work by hand (ADR 0043).

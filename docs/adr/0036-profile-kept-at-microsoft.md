# ADR 0036: The profile page, with names kept at Microsoft

- Status: Accepted
- Date: 2026-12-27
- Spec: §12, §15.2, §15.3
- Builds on: [ADR 0034](0034-accounts-and-sign-in.md)
- Changed by: [ADR 0037](0037-personal-details.md), which adds optional details, some of them in our database

## Context

The owner wants a profile page, and a first name, last name and email address for every new account. Somebody who uses Google should not have to type what Google already knows. Until now, TerraScan stores no name and no email address (ADR 0034).

Microsoft does not document whether its sign-up page takes the names from Google. A developer reports in Microsoft's forum that the page is shown, already filled in with them ([question 5627804](https://learn.microsoft.com/en-us/answers/questions/5627804/how-to-skip-the-add-details-page-in-entra-external)). Our own test without these fields gave no names from Google.

## Decision

- Names and email addresses are kept only by Microsoft Entra External ID. Our database still has only the account number, and our API never gets a name.
- The web app reads and changes the profile directly at Microsoft (Graph, `/me`), with the permission `User.ReadWrite`. It covers only the user who is signed in. The token for it is another one than the token for our API.
- Microsoft's sign-up page asks for the first and last name, and both are required. For somebody with Google they should be filled in already.
- After a sign-in, the web app checks once whether a first or last name is missing. Only then it shows the form "Finish your account", before the map. This is for accounts that were made before, and in case Google gives no name.
- When Microsoft has only a display name, the app takes its first word as the first name and the rest as the last name. The user can correct it.
- The display name at Microsoft is the first and the last name. Microsoft's sign-up page does not ask for a display name and writes `unknown`. The web app replaces that after the sign-in, and sets it again when somebody changes their details. Only the owner sees it, in the list of users.
- When Microsoft does not answer within 4 seconds, or refuses, the app opens without the names. They are not needed for a map.
- Microsoft can refuse the profile of an account that is only seconds old. It happened 4 seconds after signing up, and worked 9 seconds later. The profile page then asks again for up to 15 seconds before it shows an error.
- On the profile page (`#profile`) the user can change their name, see their email address and how they sign in, and sign out. The email address cannot be changed.
- "Change password" opens Microsoft's sign-in page, where "Forgot password?" sets a new one. TerraScan never sees a password. Somebody with only Google does not get this button.
- The content security policy allows requests to `https://graph.microsoft.com`, only in an app with a sign-in.

## Alternatives considered

- **Names in our own database:** other users or emails could use them. Rejected: nothing needs that, and we would have to protect, correct and delete personal data ourselves.
- **Only our own form, and no names on Microsoft's sign-up page:** the first version. Rejected after a test: people expect to give their name when they make the account, and the names from Google did not arrive.
- **Reading the profile through our API:** no second token in the browser. Rejected: our API would then handle personal data, and would need a client secret or certificate to ask Microsoft for it.
- **Asking for a second factor before a change, as in Microsoft's example:** safer. Rejected for now: only a name can be changed here, and a password needs a code by email.

## Consequences

- `terrascan-web` needs the permission `User.ReadWrite` in Entra, with admin consent. Password reset by email has to be switched on there.
- A script that runs in our page could change the name of the user. The content security policy allows only our own scripts.
- The check for names is only in the web app. An account without a name works with the API, which does not know names.
- Deleting the account (T-8.10) can go on this page. Microsoft does not document a way for users to delete their own account.

# ADR 0037: Personal details that a user may add

- Status: Proposed
- Date: 2026-12-27
- Spec: §11, §12, §15.2, §15.5, §15.7
- Changes: [ADR 0034](0034-accounts-and-sign-in.md) and [ADR 0036](0036-profile-kept-at-microsoft.md), which said that our database has only an account number

## Context

The owner wants users to be able to add a picture, birthday, phone number, city, province or state, and country to their profile. All of it has to be optional. The profile page must not explain where data is kept, and must not use technical terms.

Microsoft lets a user change their own city, state and country, but not a birthday or phone number ([list](https://learn.microsoft.com/en-us/graph/api/resources/users?view=graph-rest-1.0)). It does not document pictures for this kind of account.

## Decision

- City, state and country are kept at Microsoft, with the names (ADR 0036).
- Picture, birthday and phone number are kept in our database, in the table `user_details`. A user has a row only after they saved something there.
- Only the first and last name are needed. Everything else can be left empty, changed and removed.
- `GET /profile` gives these details to the user they belong to. `POST /profile` and `POST /profile/picture` change them. The paths have no id, so nobody can ask for somebody else.
- The worker has no right to read the table. Details are never in the results of a job.
- The web app makes the picture a square JPEG of 256 pixels before it is sent. The picture is drawn again, so hidden details of the file, such as the place of a photo, are left behind.
- The API accepts only a JPEG of at most 100 kB, by its first and last bytes. Nothing on our side opens it. It is sent back only to its owner, as text inside JSON.
- The phone number is not checked with a message, and TerraScan does not use it.
- Errors of the database do not show the values of a query, because errors go to the log.
- The page "Credits and privacy" says what is kept and where. The profile page does not.

## Alternatives considered

- **Everything at Microsoft:** no personal data on our side. Not possible for the birthday and phone number.
- **The picture in Blob storage:** usual for large files. Rejected: these are small, and one row per user is easier to protect and delete.
- **Opening the picture on the server to check it:** finds broken files. Rejected: reading files from strangers is a risk, and only their owner sees them.

## Consequences

- Our database now has personal data. Backups have it too.
- "Delete my account" (T-8.10) has to remove it. Deleting the row in `users` does that.
- The privacy policy (T-8.11) has to name these details and what they are for.
- Somebody who calls the API without the web app can send a JPEG with hidden details. Only they can see it.

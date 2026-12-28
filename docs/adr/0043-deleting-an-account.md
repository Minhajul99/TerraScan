# ADR 0043: Deleting an account

- Status: Proposed
- Date: 2026-12-28
- Spec: §11, §12, §15.2, §15.7
- Builds on: [ADR 0036](0036-profile-kept-at-microsoft.md), [ADR 0037](0037-personal-details.md), [ADR 0041](0041-wake-the-worker-with-a-queue.md)

## Context

Users must be able to delete their account before the app is public (ADR 0034). What belongs to a user is in three places: our database, the files of their maps, and the sign-in at Microsoft.

The API faces the internet and may only read files (ADR 0035). At Microsoft, [only an administrator can delete a user](https://learn.microsoft.com/en-us/graph/api/user-delete?view=graph-rest-1.0&tabs=http). A user can still change their own name, city, state and country.

## Decision

- The profile page has "Delete account". The user has to tick that it cannot be undone.
- **Microsoft first.** The web app empties the name, city, state and country, and calls the user "Deleted account". When this fails, nothing is deleted and the user can try again.
- **Then our database.** `POST /account/delete` deletes the row in `users`, in one transaction. The foreign keys delete the details, areas, jobs and results. Running jobs are stopped first. The path has no id, so nobody can delete the account of somebody else.
- **Then the files.** The API writes the ids of the jobs into the table `removed_jobs` and wakes the worker. The worker removes the files, after a job that still runs has stopped. A row says nothing about the user. It stays for a day, so that deleting an account does not reset the daily limit of all users together.
- **The sign-in by hand.** The owner looks for the name "Deleted account" in Entra and deletes these users within 30 days. Somebody who signs in again before that is asked for a name, and is no longer in that list.
- The API gets the right to delete rows in `users`, and in no other table.
- Prepared squares of satellite images stay in the cache. They have no link to a user, and other jobs use them.

## Alternatives considered

- **Let the API delete the files:** simpler. Rejected: a mistake or an attack on the API could then delete every map and the models.
- **Let our API delete the sign-in:** nothing to do by hand. Rejected: it needs the permission to delete every user, and a secret in the other directory.
- **Ask the user to write to us:** no work in the app. Rejected: it needs a public address, and we would have to check who writes.
- **Only mark the account as deleted, and clean up later:** could be undone for a while. Rejected: the data would stay longer than people expect.

## Consequences

- The owner has to look for deleted accounts at least every 30 days.
- Database backups and deleted files stay in Azure for 7 days. Microsoft can restore a deleted user for 30 days. The privacy policy says so ([ADR 0044](0044-public-privacy-policy.md)).
- When the storage refuses, the files stay until the worker is woken for something else. The worker does not stay awake for it, because that costs money. Each failure is an error in the log.
- The limit of jobs per user starts again after deleting the account. The limit for all users still holds.

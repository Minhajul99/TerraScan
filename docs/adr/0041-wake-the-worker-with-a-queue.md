# ADR 0041: A note in a storage queue wakes the worker

- Status: Proposed
- Date: 2026-12-28
- Spec: §10.3, §15.6
- Replaces: how workers start and stop in ADR 0002 and ADR 0007. The job queue stays in PostgreSQL.

## Context

The worker needs 2 CPU and 4 GB. The free limit of Container Apps lasts for about 25 hours of that per month, so the worker must sleep when there is nothing to do.

ADR 0002 and ADR 0007 planned a scale rule of Azure (KEDA) that counts the waiting tasks in PostgreSQL. We tried it on 2026-12-28 with the managed identity of the worker. Azure accepted the rule, but its check started without the address of the database and failed. The worker did not go to sleep, and could not have been woken. The code of KEDA only supports one kind of identity for PostgreSQL, and Container Apps does not seem to use that kind. With a password it would work, but our database has none (spec §15.7).

Microsoft documents scale rules with a managed identity for its storage queues.

## Decision

- The API leaves a note in the storage queue `wake` after it has stored a new job. Azure starts the worker while there is a note.
- A note contains only the word `work`. PostgreSQL still decides what is done, by whom and how often.
- Once a minute the worker reads the notes, and then looks for unfinished jobs. If there are none, it removes the notes that it has read. Azure stops it 5 minutes later.
- The order matters. A job is stored before its note, and the notes are read before the jobs. So no note of a waiting job is removed.
- A note ends after one day. A stuck job cannot keep the worker running for longer.
- If the API cannot leave a note after 3 attempts, it stops the job and answers 503 `not_started`. Otherwise the job would wait without an end.
- The API may only add messages, and the worker may only read and remove them. Both roles are given on this one queue.
- Azure counts only the visible notes. This works with the role that the worker has anyway.
- There is one worker at most, with 2 groups of tiles at once.
- Without `TERRASCAN_WAKE_QUEUE_URL`, nothing of this happens. Locally the worker always runs.

## Alternatives considered

- **A password for the check in PostgreSQL:** a secret that can leak, and logins with passwords would have to be allowed again.
- **A worker that never sleeps:** uses up the free limit in about a day, and then costs money.
- **The API starts the worker through the management interface of Azure:** the API is public, and would need the right to change our apps.
- **Put the tasks into the queue too:** then the state of a job is in two places. ADR 0002 rejected that.
- **The package `azure-storage-queue`:** good, but we need three small requests, and `httpx` and `azure-identity` are already there.

## Consequences

- The first job after a pause waits until the worker has started. In a first try on 2026-12-28 that took about 40 seconds, and the map of 9 tiles was ready after 105 seconds.
- The target of 2 seconds for a repeat request (spec §13) counts only while the worker is awake. Decided on 2026-12-29, after a repeat request to a sleeping worker took 47 seconds.
- The worker runs for 5 to 6 minutes after the last job, which counts towards the free limit.
- Azure looks into the queue about 86,000 times a month. That costs about 0.05 CAD.
- A job that takes longer than a day stops when its note ends, and goes on with the next job of any user.
- With more than one worker, the size of the database and the free limit have to be looked at again.

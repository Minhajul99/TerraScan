# ADR 0045: A tile is reserved for 3 minutes

- Status: Accepted
- Date: 2026-12-29
- Spec: §10.3
- Replaces: the 10-minute lease of a tile in ADR 0002. The lease of a merge stays as in ADR 0023.

## Context

A worker reserves a tile while it works on it. When the worker crashes, nobody can take the tile until the reservation (lease) ends. In the crash test in Azure ([review](../reviews/cloud-fault.md)) a map waited 10 minutes for this, and the work itself took less than 4.

The 10 minutes come from the first design, where a tile had to be finished before its lease ended. Since ADR 0032 a worker renews the leases of its tiles every minute, so the lease does not have to cover the whole work any more.

A merge is different: nobody renews its lease. A merge may take 5 minutes, and the search for buildings and roads after it 6 minutes. Each of the two gets a new lease.

## Decision

- The lease of a tile is 3 minutes. The worker renews it every minute, as before.
- The lease of a merge stays at 10 minutes. It is a value of its own, and it must be longer than the time limits of the merge and of the search.

## Alternatives considered

- **2 minutes or less:** a crash would cost less time. Rejected: one missed renewal and one late one, for example during a short problem with the database, would already be enough to lose the tiles.
- **Release the tiles of the old worker when a new one starts:** no waiting at all. Rejected: a new worker cannot know that the old one is dead. During a deployment both run for a moment.
- **Renew the lease of a merge too:** then it could also be 3 minutes. Not now: a merge takes seconds, so a crash rarely hits one.

## Consequences

- After a crash the tiles are free within 4 minutes instead of 11. The reaper looks once a minute.
- A worker that cannot reach the database for 3 minutes may lose its tiles to another worker. Then a tile is computed twice, and the second result is the same. In Azure there is only one worker, and it renews its leases before it looks for expired ones.
- Whoever changes how often the leases are renewed has to look at the 3 minutes again. A test checks that there is room for three renewals.

# ADR 0002: PostgreSQL as the job queue and tile cache

- Status: Accepted. The autoscaling is replaced by [ADR 0041](0041-wake-the-worker-with-a-queue.md), and the 10-minute lease by [ADR 0045](0045-shorter-tile-lease.md).
- Date: 2026-12-15
- Spec: §10.3 (queue and workers), §10.4 (caches), §13 (NFRs)

## Context

A job is split into tiles (up to 120), and each tile becomes a task. Workers must:

- Claim tasks in parallel without two workers taking the same one.
- Survive a crashed worker: its task must be picked up again.
- Retry failed tasks with backoff, then dead-letter them after 3 attempts.
- Skip tiles that were already processed for the same inputs (the cache).

Expected load is small: at most 100 jobs/day, 2 worker replicas, 4 tasks each. ADR 0001 already puts PostgreSQL in the stack.

## Decision

Use **PostgreSQL tables** for both the queue and the cache.

- **Queue:** the `job_tiles` table. Workers claim with `UPDATE ... WHERE id IN (SELECT ... FOR UPDATE SKIP LOCKED) RETURNING *` in a short transaction, set a 10-minute lease (`lease_until`), and never hold a transaction open while processing.
- **Crash recovery:** a reaper in each worker resets expired leases to `retry` every 60 s.
- **Retry:** 3 attempts with 30 s, 2 min and 8 min backoff (`next_attempt_at`), then `dead`.
- **Cache:** the `composites` and `tile_results` tables, keyed as in spec §10.4. The rasters live in Blob; the tables hold the paths.
- **Autoscaling:** workers scale on a SQL query that counts claimable rows (KEDA PostgreSQL scaler in Azure).

## Alternatives considered

- **Azure Service Bus or RabbitMQ:** a real broker, with dead-lettering built in. Rejected for v1: another service to run, secure and pay for. A queue message and the database state can also drift apart.
- **Redis (queue and cache):** fast, and common for this. Rejected: another service. Its cache would duplicate data that we must store in Postgres anyway, to know which results exist.
- **Celery:** a full task framework. Rejected: it still needs a broker, and it hides the lease and retry rules that the spec requires us to control and test.

## Consequences

- Job state, task state and cache live in one transactional store. A task's status and its result row change together.
- No broker secrets or network paths to secure.
- We own the claim, lease, reaper and retry code, so it needs integration tests, including one that kills a worker mid-task (T-5.7).
- Queue polling adds load to the database. Revisit if claim queries become slow at scale, or if job volume grows past about 10× the current limits.

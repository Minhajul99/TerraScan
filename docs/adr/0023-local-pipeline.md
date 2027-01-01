# ADR 0023: How jobs, workers and caches behave

- Status: Accepted. The use of TiTiler is replaced by [ADR 0038](0038-map-tiles-in-the-api.md). The time limit of a tile is changed by [ADR 0032](0032-tiles-in-groups-and-stopping.md), and its lease by [ADR 0045](0045-shorter-tile-lease.md).
- Date: 2026-12-24
- Spec: §5 (composites), §7.5 (best available), §10.3 to §10.6 (queue, caches, merge, files), §12 (limits), §14 (observability)
- Builds on: [ADR 0002](0002-postgres-queue-and-cache.md), [ADR 0009](0009-sse-for-job-status.md), [ADR 0022](0022-schema-and-database-roles.md)

## Context

Building the pipeline of M5 showed points that the spec leaves open, and three where its text does not work:

- **The merge trigger.** §10.3 lets the worker that finishes the last tile start the merge. Two workers that finish together can each see the other's tile as open, and then nobody merges. A job whose tiles all came from the cache has no last tile at all.
- **The number of attempts.** §10.3 allows 3 attempts but lists 3 waits. After the third attempt there is nothing to wait for.
- **Fresh results.** §10.4 stops the composite cache from keeping images of a window that ended less than 5 days ago. A tile result made from those images has the same problem.

## Decision

**Merging is a task of its own**

- Every free worker slot first looks for an unfinished job without open tiles, takes it with `SKIP LOCKED`, and merges it. This covers tiles that finish together, fully cached jobs and workers that stop during a merge.
- A merge has a lease (10 minutes) and at most 3 attempts, in `jobs.merge_lease_until` and `jobs.merge_attempts` (migration `0003`). After that the job is `failed`.
- All tiles dead: `failed`. Some dead: `partial`. Otherwise `succeeded`.

**Tiles**

- 3 attempts in total, with waits of 30 s and 2 min between them. Then `dead`.
- A tile whose worker stopped goes back to `retry` when its lease ends, or to `dead` after its third attempt. So a tile that crashes every worker cannot go round forever.
- A worker can only finish a tile that it still holds. The check covers the worker's name and the attempt number, so a late worker cannot overwrite the result of the new one.
- A worker that is told to stop gives its tiles back at once. That does not count as an attempt.
- Each tile and each merge runs in a process of its own with a time limit (4 and 5 minutes), which is killed when the time is up (T-5.19). That process has no database access.

**Caches**

- New jobs use a tile result again only if it was computed at least 5 days after its post window ended. `tile_results.computed_at` records when. Newer results are stored, because the job that made them needs them for its merge, but no other job uses them.
- Composites of a window that ended less than 5 days ago are not stored.
- The files of a tile result are in a folder named by a hash of its key.

**Images**

- `pre_fallback`: a pre window counts as empty when its mean number of clear views per pixel is under 1. If last year's dates are not better, the original window is kept.
- The Sentinel-1 orbit is chosen from the footprints in the catalogue, before any image is read. Until now it was chosen from the loaded pixels. This changes the output, so `pipeline_version` is now `0.2.0`.
- A Sentinel-1 composite holds the 2 bands (VV and VH) of one window, not 4. Two windows are two rows in the cache.
- Water is masked with ESA WorldCover. The models never saw water in training, because its label is Ignore (ADR 0018).
- Class layers have two bands: the class, and the certainty in percent. The second band is the maximum probability of §10.4.

**API**

- Job limits count the last 24 hours, not the calendar day. A lock makes requests that arrive together count one after the other.
- Map tiles have their own limit of 1,200 per minute, because one map view loads dozens of them. All other requests share the 60 per minute of §12.
- Rate limits are counted in each API process. With more than one process, the limit is per process.
- An event stream ends when the token does, and after 30 minutes at the latest. The client connects again. A user can have 4 open streams.
- A job without an active model for its sensors is refused with 503 `no_model`.

**Services**

- One image for the API and the workers. In Compose they start with the profile `app`.
- Each app container gets only its own database login. TiTiler is on a network without internet access that it shares only with the API. It has no port on the host and sees the files read-only.
- ONNX Runtime reports usage to Microsoft by default. `ORT_DISABLE_TELEMETRY` turns that off.

## Alternatives considered

- **Lock the job row when a tile finishes (the note in T-5.7):** also fixes two tiles that finish together. Rejected: it does not help fully cached jobs or a worker that stops during the merge.
- **Do not store fresh tile results at all:** simpler to explain. Rejected: the merge reads the paths from `tile_results`.
- **Rate limits in PostgreSQL:** exact with several API processes. Rejected for now: a write for every request. The daily and running limits, which control the cost, are in the database.
- **Orbit from the loaded pixels, as before:** slightly better when a pass covers a tile only in part. Rejected: all orbits of both windows would have to be downloaded before the cache could be checked.

## Consequences

- The spec changes in §5.1, §10.3, §10.4, §10.5, §11 and §12.
- The models were trained on composites whose orbit was chosen from pixels. Where a tile has several orbits with nearly the same number of passes, the choice can now differ.
- The before and after true-colour layers of §3 are not part of `results`. T-7.5 has to add them.
- Revisit the rate limits if the API runs as more than one process (T-8.5).

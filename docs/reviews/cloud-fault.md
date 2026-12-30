# A worker that crashes in Azure

- Date: 2026-12-29
- Task: T-9.5 (spec §10.3, §13)
- Place: the live website, with one map of 100 km² around Kingston

## Result

**No square was lost.** The worker was killed while it held 13 of 25 squares. Azure started it again by itself, and the map was finished with all 25 squares, its areas and its list of buildings and roads. It took 13 min 53 s in total, and most of that was waiting.

| Time after the request | What happened |
|---|---|
| 0:00 | The job is stored. 2 squares come from the cache, 23 wait |
| 0:50 | The worker is awake and holds 13 squares |
| 1:02 | The worker is killed, exit code 137 |
| 1:12 | Azure has started the container again |
| 1:17 | The new worker holds the 10 squares that were still waiting |
| 2:06 | These 10 are done |
| 11:16 | The 13 squares of the crashed worker are free again |
| 13:50 | All 25 squares are done |
| 13:53 | The map is finished |

At the end, 10 squares had needed one attempt and 13 had needed two. None was `dead`.

## How the worker was killed

- Azure has no command that kills a container. A restart is not the same: the worker is told to stop, and gives its squares back first.
- `kill -9 1` inside a container does nothing, because the system protects the first process from signals that come from inside.
- A limit for the CPU time of the first process works. The system itself then kills it, without a warning: `az containerapp exec` with `python -c __import__('resource').prlimit(1,0,(1,1))`.
- The worker was only killed once, and only after a check that nobody else had an unfinished job.

## What it means for a user

- **A crash costs about 10 minutes.** A square stays reserved for 10 minutes after its worker was last heard from (`LEASE_S`). Until then the map waits.
- Because of this test, a square is now reserved for 3 minutes only ([ADR 0045](../adr/0045-shorter-tile-lease.md)). The table above shows the old 10 minutes. The same crash on one computer, with the containers of the load tests, freed 11 squares after 3 min 13 s, and the map was finished with all 25 squares. The test was not repeated in Azure.

## Limits

- One crash, while the squares were computed. A crash during the merge is only tested locally (`test_a_merge_of_a_dead_worker_is_taken_over_then_given_up`).
- Only the container was killed. The loss of the whole machine under it was not tested.

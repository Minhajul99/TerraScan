# Load tests

- Date: 2026-12-29
- Task: T-9.4 (spec §13)
- Command: `python tests/load/run.py`, about 12 minutes

## Result

**All targets are met while the worker is awake.** On the website the worker sleeps when there is nothing to do, and waking it takes about 40 seconds. The target of 2 seconds for a repeat request counts only while it is awake (ADR 0041).

| Requirement | Target | Result |
|---|---|---|
| 100 km² with nothing cached | Half of the jobs under 5 min | 73 s (median), 55 to 77 s, 5 fires of 25 squares |
| The same request again | Under 2 s | 1.7 s (median), 1.8 s at worst, 30 runs |
| At least 10 jobs waiting, none lost | All finish | 12 of 12, no square failed. The last one after 93 s |
| Map tiles | Under 2 s | 0.99 s for 95% of 1,056 tiles, 1.7 s at worst, no errors, with 20 users at the same time |

## How it is measured

- A second TerraScan runs on one computer, with a database and files of its own. So nothing is cached at the start. It is removed after the run.
- The API and the worker have the limits they have in Azure: 0.5 CPU and 1 GB for the API, 2 CPUs, 4 GB and 2 slots for the worker.
- The buildings and roads of the province are loaded. Without them the last step of a job has nothing to do, and a repeat request looks faster than it is.
- The time of a job runs from the request until its status is `succeeded`.
- The limits per user and per day are raised, because one user starts all jobs.

## What the first runs found

A repeat request for Kingston first took about 3.4 s, even without the limits of Azure. The results are the same after these changes: the files of the map are identical byte for byte, and so are the areas and polygons. The buildings and roads are the same ones, with the same classes, lengths and shapes.

- **The seven layers of a map were written one after the other.** They do not depend on each other, so they are now written at the same time. They are also no longer compressed in memory before the final file is made.
- **The search for buildings and roads went through the assets one by one,** and prepared the burned polygons near each one again. A polygon can have more than 20,000 points. The search now goes through the polygons, and prepares each one once. The step takes 0.5 s instead of 1.4 s. The order is fixed in the query, because the database has no statistics yet for a job that was just stored: in a first version it chose to compare every building with every polygon.
- **Each merge imported its code again** when the worker had started with a new area, which cost 0.36 s every time. The code is now loaded once.
- **An idle worker looked for work every 0.5 s,** now every 0.2 s.

## Limits

- **A sleeping worker is not in these numbers.** In Azure a repeat request took 47 s on 2026-12-29, and about 42 s of that was the worker starting.
- This is not a test of Azure. There the files are in Blob Storage and the database is a small server of its own, so a request can take longer. The website was left out on purpose: it has limits per day, and the worker costs money.
- The map tiles are measured at the API. The browser test of the main flow (`frontend/e2e/main.spec.ts`) checks the first tile too, but on a developer's computer and with one user.
- That no job is lost when a worker is killed has its own test, `test_a_killed_worker_loses_no_task`. The same in Azure is T-9.5.

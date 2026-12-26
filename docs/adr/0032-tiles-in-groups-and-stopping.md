# ADR 0032: Neighbouring tiles together, and stopping a job

- Status: Proposed
- Date: 2026-12-26
- Spec: §10.2, §10.3, §10.7, §11, §12, §13
- Builds on: [ADR 0002](0002-postgres-queue-and-cache.md), [ADR 0023](0023-local-pipeline.md), [ADR 0024](0024-exposure-and-recovery.md)

## Context

A user waited 12 min 38 s for a fire of 67 tiles, and then 22 min 28 s for its recovery. There was no way to stop either of them.

Measurements on that fire: a tile downloaded about 350 MB, and the CPU did almost nothing. The satellite archive stores its images in blocks of 5 to 10 km, and a tile is 2.56 km wide. So neighbouring tiles downloaded the same blocks again and again. Every tile also asked the catalogue the same seven questions, about 1.8 s each.

## Decision

**Groups**

- A slot of a worker takes the oldest open task, and with it the open tasks of the same job and year in the same square of 4 × 4 tiles. The grid does not change (invariant 1): a group is only a way to share work.
- One process works on the group. It asks the catalogue once, and downloads each image once, cut to the area of the group and kept in memory. Four tiles at once then read from these copies.
- A copy keeps the pixels as they are. The results of 16 tiles were compared with those from before, and all 112 files were the same byte for byte. So `pipeline_version` stays.
- Each tile is stored when it is ready. When the process crashes or hangs, the finished tiles stay, and the rest is tried again. A tile that has failed before is tried alone, so that one bad tile cannot take others with it.
- The time limit is for silence now: the process is killed when it does not finish a download or a step for 4 minutes. The worker renews the leases of its tasks every minute.
- The model is loaded once for each group.
- Recovery loads only the four bands that it needs, instead of ten. Such a composite is not stored, because other jobs need all bands.

**Stopping**

- `POST /jobs/{id}/cancel` stops a job of the user: its open tasks and the job get the status `cancelled`. A finished job does not change, and asking twice does no harm.
- Workers look for stopped jobs every second, and kill the process that works on one. A tile that was still being worked on is thrown away.
- Finished tiles stay in the cache. The same job again starts with them. A recovery takes over the finished tiles of an earlier recovery of the same map.
- The app has a Stop button for the map and for the recovery, and then "Go on". It does not ask "Are you sure?", because nothing is lost.

**Result**

The same fire on the same laptop, with 4 slots and nothing in the cache:

| | Before | Now |
|---|---|---|
| Burn map, 67 tiles | 12 min 38 s | 2 min 40 s |
| Recovery, 86 tiles in 3 summers | 22 min 28 s | 3 min 30 s |

## Alternatives considered

- **More slots:** the connection was already full (309 Mbit/s), so more slots only download the same blocks more often.
- **The cache of GDAL for downloads:** tried. It does not see requests for several blocks at once, which are most of them.
- **Whole images on disk:** simple. Rejected: an image is about 100 km wide, and most of it is not needed.
- **Larger tiles:** they waste less. Rejected: the grid is frozen, and the models are trained on it.
- **Deleting a stopped job:** rejected, because the page of the job has to be able to say what happened.

## Consequences

- A process needs about 2 GB instead of 0.6 GB, so 4 slots need about 8 GB. A small worker in the cloud needs fewer slots (`TERRASCAN_WORKER_SLOTS`).
- The first tiles of a job are ready later, because the group downloads everything first. All of them together are ready much earlier.
- The migration `0007` has to run before the new API and worker start.

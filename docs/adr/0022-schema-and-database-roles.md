# ADR 0022: Database schema details, roles and the radar composite key

- Status: Accepted. Later records add tables and rights: [ADR 0023](0023-local-pipeline.md), [ADR 0031](0031-forest-and-property.md), [ADR 0033](0033-recovery-on-the-map.md), [ADR 0037](0037-personal-details.md) and [ADR 0043](0043-deleting-an-account.md), which lets the API delete users.
- Date: 2026-12-24
- Spec: §10.3 (queue), §10.4 (caches), §10.6 (blob layout), §11 (data model), §15.7 (database roles)
- Builds on: [ADR 0001](0001-postgis-database.md), [ADR 0002](0002-postgres-queue-and-cache.md), [ADR 0013](0013-security-baseline.md)

## Context

M5 needs the 14 tables of spec §11 that do not exist yet, and the three database roles of §15.7. The spec names the tables and roles but leaves some points open, and writing the schema showed some problems in it:

- **Radar composites can be mixed up.** The Sentinel-1 orbit is chosen from both windows of a job (§5.3), but the composite cache key holds only one window. Two jobs that share a pre window but not a post window can need different orbits, and would share one composite (M1 review, T-5.20).
- **`pre_fallback` is on the wrong table.** It says that a job's pre window had no clear view, so last year's dates were used. The composite of last year's dates is the same whichever job asked for it, so the flag cannot be a property of the composite.
- **A cached tile has no image dates.** Every result must record the newest image date per sensor. When a tile comes from the cache, nothing is read from the satellite archive, so the dates must be in the cache.
- **Claim order is random between jobs.** §10.3 claims tasks `ORDER BY job_id, id`. Job IDs are random UUIDs, so a new job can go ahead of one that has waited longer.
- **Roles belong to the server, not to one database.** Passwords must not be in migrations, and Azure will use managed identities instead of passwords.

## Decision

**Roles** (created by migration `0002`, all `NOLOGIN`, no password)

| Role | Rights |
|------|--------|
| `terrascan_migrate` | Owns every table. May create objects in the schema. |
| `terrascan_api` | Reads every table. Inserts and updates `users`, `areas`, `jobs`, `job_tiles`. |
| `terrascan_worker` | Reads `jobs`, `fires`, `assets_buildings`, `assets_roads`, `model_versions`. Updates only the columns `status`, `s1_newest`, `s2_newest`, `error` and `finished_at` of `jobs`. Reads and updates `job_tiles`. Reads, inserts and updates `composites` and `tile_results`. Reads, inserts, updates and deletes in `results`, `severity_stats`, `severity_polygons`, `affected_assets` and `recovery`. |

- The worker has no rights on `users` and `areas`. The API cannot write results. No app role can delete users, areas or jobs. A route that needs more rights adds them in its own migration.
- Logins are separate from roles. A login gets its rights by being made a member of one role: local logins with T-5.2 (API) and T-5.7 (worker), managed identities in M8. Until then, local work uses the admin user from `.env`.
- The first migration run needs an admin, because it creates the PostGIS extension and the roles.
- Every migration that adds a table also sets its owner and its grants. A test compares the rights of each role with the table above.
- A downgrade removes the tables and rights but keeps the roles, because other databases on the same server may use them.

**Caches**

- `composites` gets an `orbit` column, and it is part of the key: (tile_id, sensor, window_start, window_end, orbit, pipeline_version). It is empty for Sentinel-2, and for Sentinel-1 when passes from all orbits were used (`mixed_geometry`).
- The file path of a Sentinel-1 composite contains the orbit, or `mixed`. Without it, two orbits would have two rows but overwrite one file. The database also refuses two composites with the same path.
- The worker therefore chooses the orbit from the list of passes before it looks in the composite cache.
- `tile_results` does not need the orbit. Its key holds both windows, and they decide the orbit.
- `pre_fallback` moves from `composites` to `tile_results`. `mixed_geometry` is on both, because a job that takes a tile from the cache never looks at the composites.
- `composites` gets `newest`, and `tile_results` gets `s1_newest` and `s2_newest`.

**Keys with empty values:** unique keys that contain an optional column use `NULLS NOT DISTINCT` (PostgreSQL 15 or later). Otherwise PostgreSQL treats two empty values as different and lets duplicates in. This applies to `composites`, `tile_results` and `job_tiles`.

**Queue order:** tasks are claimed `ORDER BY id`. IDs count up, so the oldest job goes first.

**Other rules**

- `users`, `areas` and `jobs` have random UUID ids. Internal tables have counting ids or use their natural key.
- Statuses, sensors, classes and tile IDs are checked by the database.
- A job's area and parent job must belong to the same user as the job. The foreign keys include `user_id`, so a mistake in the API cannot link the data of two users.
- Deleting a user deletes their areas and jobs, and deleting a job deletes its tasks and results. Deleting an area keeps its jobs.
- `model_versions.id` is the version name, such as `sev-r34-1.0.0`. Jobs and tile results refer to it, so a result can only name a registered model. One model per kind can be active.
- `affected_assets` copies the geometry and has no foreign key to the asset tables, so loading newer assets does not change old results.

## Alternatives considered

- **Login roles with passwords in the migration:** ready to use at once. Rejected: passwords would pass through migration code, and Azure would not use them.
- **A separate SQL script for the roles:** no admin rights in migrations. Rejected: ADR 0013 puts the roles in the migrations, and grants in another file could fall behind the tables.
- **Give the API write access to every app table, as §15.7 said:** fewer grants to maintain. Rejected: a bug in the API could then change results or the shared cache.
- **Use both windows as the composite key:** also fixes the orbit problem. Rejected: jobs that share only a pre window could no longer share its composite, which is what this cache is for.
- **Store 0 instead of an empty orbit:** no need for `NULLS NOT DISTINCT`. Rejected: 0 looks like a real orbit number.

## Consequences

- The spec changes in §10.3, §10.4, §10.6, §11 and §15.7. T-5.20 is done with T-5.1.
- Models must be in `model_versions` before a job can use them (T-5.9).
- The maximum probability of each tile (§10.4) has no path of its own, because §10.6 has no file for it. T-5.8 stores it as a second band or adds a column.
- When every tile of a job comes from the cache, no worker finishes a last task, and the API cannot write results. Workers must therefore also look for unfinished jobs without open tasks (T-5.7).
- Whether an Azure admin, who is not a superuser, can run the first migration is checked in T-8.5.
- Revisit the grants when a route needs to delete data, such as account deletion.

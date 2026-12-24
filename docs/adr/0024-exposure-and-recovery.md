# ADR 0024: Buildings, roads and recovery in detail

- Status: Proposed
- Date: 2026-12-24
- Spec: §8 (exposure and recovery), §10.2 (job lifecycle), §11 (data model), §15.5 (sensitive outputs)
- Builds on: [ADR 0006](0006-likely-affected-wording.md), [ADR 0022](0022-schema-and-database-roles.md), [ADR 0023](0023-local-pipeline.md)

## Context

Spec §8 says what to count and compare. Building it needed decisions that the spec leaves open:

- **8-connected polygons cross themselves.** §8.2 joins pixels that touch at a corner. The resulting shapes are often invalid, and PostGIS can fail on them.
- **An empty list has two meanings.** "No building was affected" and "we have no building data here" must not look the same.
- **The control ring can be burned.** The ring lies 0.5 to 2 km outside the burned area. When a user's area ends inside a burn, the map does not show the rest of the fire, and the ring would lie in it.
- **Recovery needs means over many tiles**, but each tile is a task of its own.

## Decision

**Assets**

- OSM comes from a dated Geofabrik extract. `python -m terrascan.exposure.assets <date>` downloads it, checks the md5 file where Geofabrik has one, and replaces the assets in one transaction. Assets that are still there keep their id.
- Microsoft footprints have no date per building. The date of the file, 8 May 2019, is their source date. The download is checked against a fixed sha256. The footprints have no ids, so the id is a hash of the shape.
- Only the shape, the source id and, for roads, the type are read. Names and addresses never reach the database.
- Besides the paths of §8.1, `corridor`, `proposed` and `construction` are not roads. `building=no` and `building=proposed` are not buildings.

**Exposure**

- Polygons join pixels that share an edge (4-connectivity). The covered area is the same as with 8, and every shape is valid.
- Only the burned classes (2 to 5) are stored as polygons.
- Uncertain pixels are included, although the area statistics leave them out. Leaving a building out because the model was unsure would hide it.
- The step is one transaction in PostGIS after the map is stored. The job has the status `exposure` meanwhile. If the step fails three times, the job still succeeds and `results.exposure` is `failed`.
- `results.exposure` is `available`, `outside_region`, `no_assets` or `failed`. The API shows everything but the first as `not_available` with the reason. The dates of the data used are stored with the result.
- "In NL" means inside the NL outline plus 6 km, because areas on the coast include some sea.
- `affected_assets` records the source, so that counts can be split into OSM and Microsoft.
- A road that crosses two classes has one row per class. A building has one row, with its most serious class.

**Recovery**

- The tasks cover the area plus 2 km. A tile without burned pixels and without ring loads no images.
- Each task stores sums and pixel counts in `job_tiles.stats`. The last step adds them up, so large and small tiles have the right weight.
- The ring is forest (WorldCover class 10) that is outside every fire perimeter in our catalogue up to that year. Burned patches under 1 ha do not push the ring away, but are never part of it.
- Uncertain pixels are left out here, because a mean needs clean classes and not complete ones.
- The recovery index is empty when there is less than 1 ha of clear control forest, or when its mean NBR is under 0.1.
- Years go from the first summer after the fire to the last one that is over, at most 10.
- Asking for the same years again returns the existing job. Recovery jobs count towards the job limits.

## Alternatives considered

- **Repair 8-connected shapes with `ST_MakeValid`:** keeps the text of the spec. Rejected: slower, and it splits the shapes at the corners anyway.
- **Join buildings on the raster instead of polygons:** faster. Rejected: the polygons are needed for roads, and PostGIS has the index.
- **A table for the sums per tile:** cleaner than a JSON column. Rejected: one more table with grants, for numbers that nobody reads after the job.
- **Ring only inside the user's area:** no unknown burns. Rejected: an area drawn tightly around a fire, as the fire list gives it, has no unburned land inside.

## Consequences

- The spec changes in §8.1, §8.2, §8.4, §10.2 and §11. Migration `0004` adds the columns.
- OSM changes after a fire: burned houses get deleted, and mappers add buildings in the area. For an old fire, today's extract is not the state before the fire. [The Kingston review](../reviews/kingston.md) compares both.
- Buildings built after the date of the Microsoft imagery and missing in OSM are not found.
- The ring can still contain a fire that is not in the catalogue, for example one from this month.

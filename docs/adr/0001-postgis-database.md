# ADR 0001: PostgreSQL 16 + PostGIS as the database

- Status: Accepted. PostGIS version superseded by [ADR 0014](0014-postgis-3-6.md).
- Date: 2026-12-15
- Spec: §8.1 (asset data), §10 (job queue), §11 (data model), §15 (security)

## Context

TerraScan stores three kinds of data:

1. **Relational records:** users, areas, jobs, job tiles, cache entries, results and statistics. Every owned row is loaded by `(id, user_id)`.
2. **Vector geometry:** user areas, fire perimeters (NBAC, CNFDB), job polygons, severity polygons, building footprints (OSM, Microsoft) and roads (OSM).
3. **Rasters:** S1 and S2 composites and severity, radar and recovery outputs.

The system needs:

- Spatial joins between severity polygons and buildings or roads to find "likely affected" assets.
- Correct area (km²) and length (km) on EPSG:4326 storage.
- Validation of user polygons (validity, vertex count) with bound parameters.
- A work queue that several workers can claim from safely, with leases and retries (`FOR UPDATE SKIP LOCKED`).
- Transactions and foreign keys for owner-scoped data.
- A managed cloud service on Azure that supports managed identity auth.

## Decision

Use **PostgreSQL 16 with PostGIS 3.4** as the only database.

- Local: the `postgis/postgis:16-3.4` image in Docker Compose.
- Cloud: Azure Database for PostgreSQL Flexible Server with the PostGIS extension, accessed with managed identity.
- Access through SQLAlchemy (with GeoAlchemy2 for geometry types) and Alembic migrations. Bound parameters only.
- Store geometry in EPSG:4326 with a GiST index on every geometry column. Compute area and length as `geography`.
- The tile work queue lives in the `job_tiles` table and uses `SKIP LOCKED` claims, leases and a reaper (spec §10). The queue design itself gets its own ADR.
- **Rasters are not stored in the database.** They are stored as COGs in Blob storage, and the database keeps only their paths and metadata.

## Alternatives considered

- **SQLite / SpatiaLite:** no server and simple to run. Rejected: one writer at a time and no `SKIP LOCKED`, so it cannot support parallel workers. There is no managed Azure service.
- **MongoDB / Cosmos DB:** flexible schema and basic geo queries. Rejected: weak spatial joins and geodesic measurement, and our data is relational (owner scoping, job and tile foreign keys).
- **PostgreSQL + a separate queue (Redis, RabbitMQ, Azure Service Bus):** a dedicated broker. Rejected for v1: it adds a service to run and secure. Job volume (≤ 100 jobs/day) is well within what a Postgres-backed queue handles.
- **PostGIS raster (`postgis_raster`):** keep rasters in the database. Rejected: it makes the database large and backups slow, and TiTiler reads COGs from object storage more efficiently.

## Consequences

- One database to run, back up, secure and migrate. This means fewer secrets and fewer network paths (spec §15).
- Spatial work (exposure join, polygon validation, area statistics) runs in SQL next to the data.
- The database must never be public. Access is by managed identity in the cloud and by a local-only password in Docker Compose.
- The queue load and the spatial load share one server. If the queue becomes a bottleneck, a new ADR can move it to a dedicated broker.
- Developers need PostGIS locally, either through Docker Compose (T-0.3) or a local install. Integration tests need a running PostGIS. Unit tests do not.

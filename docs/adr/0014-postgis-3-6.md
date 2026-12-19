# ADR 0014: Move from PostGIS 3.4 to 3.6

- Status: Accepted
- Date: 2026-12-19
- Spec: §11 (data model), §15.8 (supply chain)
- Supersedes: only the PostGIS version in [ADR 0001](0001-postgis-database.md). The rest of ADR 0001 stands.

## Context

ADR 0001 chose PostgreSQL 16 with PostGIS 3.4. Dependabot then proposed the `postgis/postgis:16-3.6` image, and it was merged into `docker-compose.yml`. CI and ADR 0001 still said 3.4.

- The local, CI and cloud databases should run the same PostGIS minor version, so that tests show what production does.
- Azure Database for PostgreSQL Flexible Server lists PostGIS 3.6.4 for PostgreSQL 16 ([extension versions](https://learn.microsoft.com/en-us/azure/postgresql/extensions/concepts-extensions-versions), checked 2026-12-19).
- The app has no tables yet. The schema starts with T-5.1.

## Decision

Use **PostgreSQL 16 with PostGIS 3.6** everywhere.

- `docker-compose.yml` and `.github/workflows/ci.yml` use the same `postgis/postgis:16-3.6` image, pinned to the same digest.
- An integration test checks that the database runs PostGIS 3.6.
- Dependabot may propose rebuilt 16-3.6 images. It ignores new PostgreSQL major versions and new PostGIS minor versions, because those need a new ADR.

## Alternatives considered

- **Go back to 3.4:** no change to ADR 0001. Rejected: Azure lists 3.6 for PostgreSQL 16, so local and CI tests would run on an older version than production.
- **Let Dependabot move PostGIS minor versions freely:** less manual work. Rejected: it only updates `docker-compose.yml`, so CI would keep testing the old version without anyone noticing.

## Consequences

- Upgrading now is cheap, because there is no app data to migrate.
- A local database volume created with 3.4 needs `ALTER EXTENSION postgis UPDATE;` once.
- When Dependabot proposes a new digest, the same digest must be copied to `ci.yml` in that PR.
- Check the PostGIS version Azure offers again before creating the cloud database (T-8.1).

"""Rights of the three database roles (spec §15.7, ADR 0022)."""

import os
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, text
from sqlalchemy.exc import ProgrammingError

from terrascan.db.models import Base

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("TERRASCAN_DATABASE_URL"),
        reason="TERRASCAN_DATABASE_URL not set (copy .env.example to .env)",
    ),
]

MIGRATE, API, WORKER = "terrascan_migrate", "terrascan_api", "terrascan_worker"
READ = {"SELECT"}
ADD = {"SELECT", "INSERT", "UPDATE"}
ALL = ADD | {"DELETE"}
API_RIGHTS = {
    "users": ALL,  # deleting a user deletes everything that belongs to them (ADR 0043)
    "user_details": ADD,
    "areas": ADD,
    "jobs": ADD,
    "job_tiles": ADD,
    "removed_jobs": {"SELECT", "INSERT"},
}
# UPDATE on jobs is for some columns only, so it is not in this table.
WORKER_RIGHTS = {
    "users": set[str](),
    "user_details": set[str](),
    "areas": set[str](),
    "fires": READ,
    "jobs": READ,
    "job_tiles": {"SELECT", "UPDATE"},
    "removed_jobs": {"SELECT", "UPDATE", "DELETE"},
    "composites": ADD,
    "tile_results": ADD,
    "results": ALL,
    "severity_stats": ALL,
    "land_stats": ALL,
    "severity_polygons": ALL,
    "affected_assets": ALL,
    "recovery": ALL,
    "recovery_maps": ALL,
    "assets_buildings": READ,
    "assets_roads": READ,
    "model_versions": READ,
}


def rights(db: Connection, role: str) -> dict[str, set[str]]:
    query = text("SELECT has_table_privilege(:role, :table, :right)")
    return {
        table: {
            right
            for right in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
            if db.execute(query, {"role": role, "table": table, "right": right}).scalar_one()
        }
        for table in Base.metadata.tables
    }


@contextmanager
def acting_as(db: Connection, role: str) -> Iterator[None]:
    """Run as one of the roles, then go back to the admin."""
    db.execute(text("SELECT set_config('role', :role, true)"), {"role": role})
    yield
    db.execute(text("RESET ROLE"))


def forbidden(db: Connection, statement: str) -> bool:
    try:
        with db.begin_nested():
            db.execute(text(statement))
    except ProgrammingError as error:
        return "permission denied" in str(error)
    return False


def add_task(db: Connection) -> None:
    db.execute(
        text(
            "WITH u AS (INSERT INTO users (entra_oid) VALUES ('someone') RETURNING id), "
            "j AS (INSERT INTO jobs (user_id, job_type, geom, epsg, fire_start, pre_start, "
            "pre_end, post_start, post_end, sensors, pipeline_version) "
            "SELECT id, 'severity', ST_Multi(ST_MakeEnvelope(-53.2, 47.7, -53, 47.9, 4326)), "
            "32622, '2025-08-03', '2025-06-19', '2025-08-02', '2025-08-20', '2025-09-19', "
            "ARRAY['s2'], '0.1.0' FROM u RETURNING id) "
            "INSERT INTO job_tiles (job_id, tile_id) SELECT id, '32622-0128-2084' FROM j"
        )
    )


def test_api_rights_match_the_adr(db: Connection) -> None:
    assert rights(db, API) == {t: API_RIGHTS.get(t, READ) for t in Base.metadata.tables}


def test_worker_rights_match_the_adr(db: Connection) -> None:
    assert rights(db, WORKER) == WORKER_RIGHTS


def test_worker_updates_only_job_progress(db: Connection) -> None:
    query = text("SELECT has_column_privilege(:role, 'jobs', :column, 'UPDATE')")
    allowed = {
        c.name
        for c in Base.metadata.tables["jobs"].columns
        if db.execute(query, {"role": WORKER, "column": c.name}).scalar_one()
    }
    assert allowed == {
        "status",
        "s1_newest",
        "s2_newest",
        "error",
        "finished_at",
        "merge_attempts",
        "merge_lease_until",
    }


def test_roles_cannot_log_in_or_administer(db: Connection) -> None:
    query = text(
        "SELECT rolname FROM pg_roles WHERE rolname = ANY(:roles) AND NOT "
        "(rolcanlogin OR rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls)"
    )
    roles = [MIGRATE, API, WORKER]
    assert set(db.execute(query, {"roles": roles}).scalars()) == set(roles)


def test_migrate_owns_every_table(db: Connection) -> None:
    query = text("SELECT tablename, tableowner FROM pg_tables WHERE schemaname = 'public'")
    owners = {name: owner for name, owner in db.execute(query)}
    for table in [*Base.metadata.tables, "alembic_version"]:
        assert owners[table] == MIGRATE, table


def test_only_migrate_can_create_tables(db: Connection) -> None:
    query = text("SELECT has_schema_privilege(:role, 'public', 'CREATE')")
    can = {r: db.execute(query, {"role": r}).scalar_one() for r in (MIGRATE, API, WORKER)}
    assert can == {MIGRATE: True, API: False, WORKER: False}


def test_worker_can_claim_but_not_read_users(db: Connection) -> None:
    add_task(db)
    claim = text(
        "UPDATE job_tiles SET status = 'claimed', claimed_by = 'w1', "
        "lease_until = now() + interval '10 min', attempts = attempts + 1 "
        "WHERE id IN (SELECT id FROM job_tiles WHERE status IN ('pending', 'retry') "
        "AND next_attempt_at <= now() ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) "
        "RETURNING tile_id, attempts"
    )
    with acting_as(db, WORKER):
        assert db.execute(claim).all() == [("32622-0128-2084", 1)]
        db.execute(text("UPDATE jobs SET status = 'running'"))
        assert forbidden(db, "SELECT * FROM users")
        assert forbidden(db, "UPDATE jobs SET user_id = gen_random_uuid()")


def test_api_can_add_a_job_but_not_a_result(db: Connection) -> None:
    with acting_as(db, API):
        add_task(db)
        assert forbidden(
            db,
            "INSERT INTO results (job_id, best_path, source_path) SELECT id, 'a', 'b' FROM jobs",
        )
        assert forbidden(db, "DELETE FROM jobs")


def test_migrating_where_the_roles_already_exist(
    db: Connection, empty_db: Connection, alembic_config: Config
) -> None:
    """The roles belong to the server, so a second database finds them already there."""
    owner = text("SELECT tableowner FROM pg_tables WHERE tablename = 'fires'")
    admin = empty_db.execute(text("SELECT current_user")).scalar_one()

    command.upgrade(alembic_config, "head")
    assert empty_db.execute(owner).scalar_one() == MIGRATE

    command.downgrade(alembic_config, "0001")
    assert empty_db.execute(owner).scalar_one() == admin
    left = text("SELECT has_table_privilege(:role, 'fires', 'SELECT')")
    assert not any(empty_db.execute(left, {"role": r}).scalar_one() for r in (API, WORKER))

    command.upgrade(alembic_config, "head")
    assert rights(empty_db, WORKER) == WORKER_RIGHTS

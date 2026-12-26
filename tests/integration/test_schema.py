"""Table rules of the schema (spec §11, ADR 0022)."""

import os
import uuid
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Row, column, insert, table, text
from sqlalchemy.exc import IntegrityError

from terrascan.db.models import Base

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("TERRASCAN_DATABASE_URL"),
        reason="TERRASCAN_DATABASE_URL not set (copy .env.example to .env)",
    ),
]

AREA = "SRID=4326;MULTIPOLYGON(((-53.2 47.7, -53 47.7, -53 47.9, -53.2 47.7)))"
ROAD = "SRID=4326;LINESTRING(-53.2 47.7, -53 47.9)"
TILE = "32622-0128-2084"
WINDOWS = {
    "pre_start": "2025-06-19",
    "pre_end": "2025-08-02",
    "post_start": "2025-08-20",
    "post_end": "2025-09-19",
}
S1 = {
    "tile_id": TILE,
    "sensor": "s1",
    "window_start": "2025-06-19",
    "window_end": "2025-08-02",
    "pipeline_version": "0.1.0",
    "path": "composites/a.tif",
}
S2 = S1 | {"sensor": "s2"}
TILE_RESULT = {
    "tile_id": TILE,
    **WINDOWS,
    "sensors": ["s2"],
    "pipeline_version": "0.1.0",
    "best_path": "best.tif",
    "source_path": "source.tif",
}


def add(db: Connection, name: str, /, **values: Any) -> Row[Any]:
    """Insert one row and return it. Plain SQL, so the database itself is tested."""
    statement = insert(table(name, *map(column, values))).values(values)
    return db.execute(statement.returning(text("*"))).one()


def refused(db: Connection, name: str, /, **values: Any) -> bool:
    """Whether a database rule rejects the row."""
    try:
        with db.begin_nested():
            add(db, name, **values)
    except IntegrityError:
        return True
    return False


def add_user(db: Connection) -> uuid.UUID:
    user: uuid.UUID = add(db, "users", entra_oid=uuid.uuid4().hex).id
    return user


def job_values(user: uuid.UUID) -> dict[str, Any]:
    return {
        "user_id": user,
        "job_type": "severity",
        "geom": AREA,
        "epsg": 32622,
        "fire_start": "2025-08-03",
        **WINDOWS,
        "sensors": ["s1", "s2"],
        "pipeline_version": "0.1.0",
    }


def add_job(db: Connection, **changes: Any) -> uuid.UUID:
    job: uuid.UUID = add(db, "jobs", **(job_values(add_user(db)) | changes)).id
    return job


def count(db: Connection, name: str) -> int:
    return int(db.execute(text("SELECT count(*) FROM " + name)).scalar_one())  # noqa: S608


def test_every_spec_table_exists(db: Connection) -> None:
    query = text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    names = set(db.execute(query).scalars()) - {"alembic_version", "spatial_ref_sys"}
    assert names == set(Base.metadata.tables)
    assert len(names) == 17


def rules(db: Connection) -> set[tuple[str, str]]:
    """Every constraint and index of our tables, as PostgreSQL describes them."""
    query = text(
        "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid::regclass::text = ANY(:tables) "
        "UNION ALL SELECT indexname, indexdef FROM pg_indexes "
        "WHERE schemaname = 'public' AND tablename = ANY(:tables)"
    )
    rows = db.execute(query, {"tables": list(Base.metadata.tables)})
    return {(name, definition) for name, definition in rows}


def test_rules_match_the_models(db: Connection, empty_db: Connection) -> None:
    """Alembic does not compare check constraints, so this does."""
    empty_db.execute(text("CREATE EXTENSION postgis"))
    Base.metadata.create_all(empty_db)
    expected = rules(empty_db)
    assert len(expected) > 50
    assert rules(db) == expected


def test_every_geometry_has_a_gist_index(db: Connection) -> None:
    columns = db.execute(
        text(
            "SELECT f_table_name, f_geometry_column, srid FROM geometry_columns "
            "WHERE f_table_schema = 'public'"
        )
    ).all()
    assert {name for name, _, _ in columns} == {
        "fires",
        "areas",
        "jobs",
        "severity_polygons",
        "assets_buildings",
        "assets_roads",
        "affected_assets",
    }
    assert {srid for _, _, srid in columns} == {4326}
    definitions = db.execute(
        text("SELECT tablename, indexdef FROM pg_indexes WHERE schemaname = 'public'")
    ).all()
    for name, geom, _ in columns:
        assert any(t == name and f"USING gist ({geom})" in d for t, d in definitions), name


def test_fires_survive_upgrade_and_downgrade(empty_db: Connection, alembic_config: Config) -> None:
    command.upgrade(alembic_config, "0001")
    for source_id in ("a", "b"):
        add(
            empty_db,
            "fires",
            source="nbac",
            source_id=source_id,
            year=2025,
            dates_disagree=False,
            area_ha=1.0,
            prescribed=False,
            ecozone="Boreal Shield",
            geom=AREA,
        )
    query = text("SELECT id, source_id FROM fires ORDER BY id")
    before = empty_db.execute(query).all()
    assert len(before) == 2
    command.upgrade(alembic_config, "head")
    assert empty_db.execute(query).all() == before
    command.downgrade(alembic_config, "0001")
    assert empty_db.execute(query).all() == before


def test_composite_key(db: Connection) -> None:
    mixed = S1 | {"mixed_geometry": True}
    add(db, "composites", **S1 | {"orbit": 105, "path": "1.tif"})
    add(db, "composites", **S1 | {"orbit": 32, "path": "2.tif"})
    add(db, "composites", **mixed | {"path": "3.tif"})
    add(db, "composites", **S2 | {"path": "4.tif"})
    # New paths, so only the key can refuse these.
    assert refused(db, "composites", **S1 | {"orbit": 105, "path": "5.tif"})
    assert refused(db, "composites", **mixed | {"path": "6.tif"})
    assert refused(db, "composites", **S2 | {"path": "7.tif"})


def test_two_composites_cannot_share_a_file(db: Connection) -> None:
    add(db, "composites", **S1, orbit=105)
    assert refused(db, "composites", **S1, orbit=32)


def test_composite_orbit_rules(db: Connection) -> None:
    assert refused(db, "composites", **S1)
    assert refused(db, "composites", **S1, orbit=105, mixed_geometry=True)
    assert refused(db, "composites", **S1, orbit=176)
    assert refused(db, "composites", **S2, orbit=105)
    assert refused(db, "composites", **S2, mixed_geometry=True)


def test_same_tile_twice_in_a_job(db: Connection) -> None:
    job = add_job(db)
    add(db, "job_tiles", job_id=job, tile_id=TILE)
    assert refused(db, "job_tiles", job_id=job, tile_id=TILE)
    add(db, "job_tiles", job_id=job, tile_id=TILE, year=2026)
    add(db, "job_tiles", job_id=job, tile_id=TILE, year=2027)
    assert refused(db, "job_tiles", job_id=job, tile_id=TILE, year=2026)


def test_same_tile_result_twice(db: Connection) -> None:
    add(db, "model_versions", id="sev-r34-1.0.0", kind="sev", sha256="a" * 64)
    values = TILE_RESULT | {"sev_model_version": "sev-r34-1.0.0"}
    add(db, "tile_results", **values)
    assert refused(db, "tile_results", **values)
    add(db, "tile_results", **values | {"pipeline_version": "0.2.0"})


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "done"},
        {"sensors": []},
        {"sensors": ["s3"]},
        {"sensors": ["s2", "s1"]},  # one order only, or equal cache keys would differ
        {"epsg": 26922},
        {"job_type": "recovery"},  # no parent job
        {"pre_start": None},
        {"post_end": "2025-08-01"},  # before post_start
        {"sev_model_version": "not-registered"},
    ],
)
def test_bad_jobs_are_rejected(db: Connection, changes: dict[str, Any]) -> None:
    values = job_values(add_user(db))
    assert refused(db, "jobs", **values | changes)
    add(db, "jobs", **values)  # the same job without the bad value is fine


def test_a_severity_job_has_no_parent(db: Connection) -> None:
    values = job_values(add_user(db))
    parent = add(db, "jobs", **values).id
    assert refused(db, "jobs", **values, parent_job_id=parent)
    add(db, "jobs", **values | {"job_type": "recovery", "parent_job_id": parent})


def test_a_job_cannot_use_another_users_area_or_job(db: Connection) -> None:
    owner, other = add_user(db), add_user(db)
    area = add(db, "areas", user_id=owner, name="Kingston", geom=AREA).id
    parent = add(db, "jobs", **job_values(owner), area_id=area).id
    assert refused(db, "jobs", **job_values(other), area_id=area)
    recovery = {"job_type": "recovery", "parent_job_id": parent}
    assert refused(db, "jobs", **job_values(other) | recovery)
    add(db, "jobs", **job_values(owner) | recovery)


def test_a_cached_tile_says_when_orbits_were_mixed(db: Connection) -> None:
    assert add(db, "tile_results", **TILE_RESULT).mixed_geometry is False


def test_other_bad_values_are_rejected(db: Connection) -> None:
    job = add_job(db)
    assert refused(db, "job_tiles", job_id=job, tile_id="32622-128-2084")
    assert refused(db, "job_tiles", job_id=job, tile_id=TILE, status="claimed")  # no lease
    assert refused(db, "severity_stats", job_id=job, **{"class": 6}, area_km2=1, uncertain_km2=0)
    assert refused(db, "severity_stats", job_id=job, **{"class": 4}, area_km2=-1, uncertain_km2=0)
    road = {"job_id": job, "asset_type": "road", "asset_id": 1, "class": 4, "source": "osm"}
    road["geom"] = ROAD
    assert refused(db, "affected_assets", **road)  # no length
    add(db, "affected_assets", **road, length_km=1.2)
    assert refused(db, "model_versions", id="x", kind="sev", sha256="abc")


def test_one_active_model_per_kind(db: Connection) -> None:
    add(db, "model_versions", id="sev-1", kind="sev", sha256="a" * 64, active=True)
    add(db, "model_versions", id="sev-2", kind="sev", sha256="b" * 64)
    add(db, "model_versions", id="sar-1", kind="sar", sha256="c" * 64, active=True)
    assert refused(db, "model_versions", id="sev-3", kind="sev", sha256="d" * 64, active=True)


def test_deleting_an_area_keeps_its_jobs(db: Connection) -> None:
    user = add_user(db)
    area = add(db, "areas", user_id=user, name="Kingston", geom=AREA).id
    job = add(db, "jobs", **job_values(user), area_id=area).id
    db.execute(text("DELETE FROM areas WHERE id = :id"), {"id": area})
    assert db.execute(text("SELECT id, area_id FROM jobs")).all() == [(job, None)]


def test_deleting_a_user_deletes_their_data(db: Connection) -> None:
    user = add_user(db)
    add(db, "areas", user_id=user, name="Kingston", geom=AREA)
    job = add(db, "jobs", **job_values(user)).id
    add(db, "jobs", **job_values(user) | {"job_type": "recovery", "parent_job_id": job})
    add(db, "job_tiles", job_id=job, tile_id=TILE)
    add(db, "results", job_id=job, best_path="best.tif", source_path="source.tif")
    add(db, "composites", **S2)
    db.execute(text("DELETE FROM users WHERE id = :id"), {"id": user})
    assert [count(db, n) for n in ("areas", "jobs", "job_tiles", "results")] == [0, 0, 0, 0]
    assert count(db, "composites") == 1

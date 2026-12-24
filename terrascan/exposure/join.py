"""Buildings and roads that a burned class touches (spec §8.2, ADR 0024)."""

import uuid

from sqlalchemy import Connection, text

# From least to most serious. "Severity unknown" is between Low and Moderate (spec §8.2).
RANK = (2, 5, 3, 4)
BUFFER_M = 10  # one pixel

_CLEAR = text("DELETE FROM affected_assets WHERE job_id = :job")
_BUILDINGS = text("""
    WITH near AS MATERIALIZED (
        SELECT b.id, b.source, b.geom,
            ST_Transform(ST_Buffer(ST_Transform(b.geom, j.epsg), :buffer), 4326) AS reach
        FROM jobs j JOIN assets_buildings b ON b.geom && ST_Expand(j.geom, 0.001)
        WHERE j.id = :job)
    INSERT INTO affected_assets (job_id, asset_type, asset_id, class, source, geom)
    SELECT DISTINCT ON (n.id) :job, 'building', n.id, p.class, n.source, n.geom
    FROM near n JOIN severity_polygons p ON p.job_id = :job AND ST_Intersects(p.geom, n.reach)
    ORDER BY n.id, array_position(CAST(:rank AS smallint[]), p.class::smallint) DESC
""")
_ROADS = text("""
    INSERT INTO affected_assets (job_id, asset_type, asset_id, class, source, length_km, geom)
    SELECT :job, 'road', id, class, 'osm', ST_Length(part::geography) / 1000, part
    FROM (
        SELECT r.id, p.class,
            ST_Union(ST_CollectionExtract(ST_Intersection(r.geom, p.geom), 2)) AS part
        FROM jobs j JOIN assets_roads r ON r.geom && j.geom
        JOIN severity_polygons p ON p.job_id = :job AND ST_Intersects(p.geom, r.geom)
        WHERE j.id = :job
        GROUP BY r.id, p.class) parts
    WHERE ST_Length(part) > 0
""")
_DATES = text("""
    SELECT (SELECT source_date FROM assets_buildings WHERE source = 'osm' LIMIT 1) AS osm,
        (SELECT source_date FROM assets_buildings WHERE source = 'msft' LIMIT 1) AS msft
""")
_DONE = text(
    "UPDATE results SET exposure = :exposure, osm_date = :osm, msft_date = :msft "
    "WHERE job_id = :job"
)


def record(db: Connection, job_id: uuid.UUID, exposure: str) -> None:
    """Why a job has no list of assets."""
    db.execute(_DONE, {"job": job_id, "exposure": exposure, "osm": None, "msft": None})


def find_affected(db: Connection, job_id: uuid.UUID) -> str:
    """Fill affected_assets from severity_polygons. Running it again gives the same rows.

    Without any OSM buildings in the database the answer is no_assets. An empty list would
    say that nothing was affected.
    """
    dates = db.execute(_DATES).one()
    if dates.osm is None:
        record(db, job_id, "no_assets")
        return "no_assets"
    db.execute(_CLEAR, {"job": job_id})
    db.execute(_BUILDINGS, {"job": job_id, "buffer": BUFFER_M, "rank": list(RANK)})
    db.execute(_ROADS, {"job": job_id})
    db.execute(
        _DONE, {"job": job_id, "exposure": "available", "osm": dates.osm, "msft": dates.msft}
    )
    return "available"

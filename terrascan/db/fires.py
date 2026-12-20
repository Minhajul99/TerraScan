"""Write the fire catalogue to the fires table."""

from typing import Any

import geopandas as gpd  # type: ignore[import-untyped]
import pandas as pd  # type: ignore[import-untyped]
import shapely
from psycopg import sql
from sqlalchemy import Connection

from terrascan.db.models import Fire

COLUMNS = [c.name for c in Fire.__table__.columns if c.name not in ("id", "geom")]
KEY = ("source", "source_id")

_ALL = [*COLUMNS, "geom"]
_NAMES = sql.SQL(", ").join(map(sql.Identifier, _ALL))
_CREATE = sql.SQL(
    "CREATE TEMP TABLE new_fires ON COMMIT DROP AS SELECT {} FROM fires WITH NO DATA"
).format(_NAMES)
_COPY = sql.SQL("COPY new_fires ({}) FROM STDIN").format(_NAMES)
_UPSERT = sql.SQL(
    "INSERT INTO fires ({names}) SELECT {names} FROM new_fires "
    "ON CONFLICT (source, source_id) DO UPDATE SET {updates}"
).format(
    names=_NAMES,
    updates=sql.SQL(", ").join(
        sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(n)) for n in _ALL if n not in KEY
    ),
)
_DELETE_OLD = sql.SQL(
    "DELETE FROM fires WHERE NOT EXISTS (SELECT FROM new_fires "
    "WHERE new_fires.source = fires.source AND new_fires.source_id = fires.source_id)"
)


def _value(value: Any) -> Any:
    return None if pd.isna(value) else value


def replace_fires(connection: Connection, catalogue: gpd.GeoDataFrame) -> int:
    """Make the table equal to the catalogue. Returns how many old fires were removed.

    Fires that stay keep their id. Run it inside one transaction, so readers never see a
    half-loaded table. COPY sends one fire at a time: NBAC has 46 million vertices, and
    large INSERT batches crashed the database driver.
    """
    if catalogue.empty:
        raise ValueError("refusing to replace the fires table with an empty catalogue")
    driver = connection.connection.driver_connection
    assert driver is not None  # noqa: S101 - narrows the type, always set on an open connection
    with driver.cursor() as cursor:
        cursor.execute(_CREATE)
        with cursor.copy(_COPY) as copy:
            for record in catalogue.to_dict("records"):
                geom = shapely.to_wkb(
                    shapely.set_srid(record["geometry"], 4326), hex=True, include_srid=True
                )
                copy.write_row([*(_value(record[name]) for name in COLUMNS), geom])
        cursor.execute(_UPSERT)
        cursor.execute(_DELETE_OLD)
        removed: int = cursor.rowcount
        cursor.execute("DROP TABLE new_fires")
    return removed

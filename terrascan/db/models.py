"""Database tables (spec §11). Change them together with an Alembic migration."""

from datetime import date
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, CheckConstraint, Identity, Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class of every table."""


class Fire(Base):
    """A known fire. NBAC fires are polygons, CNFDB-only fires are points (ADR 0016)."""

    __tablename__ = "fires"
    __table_args__ = (
        UniqueConstraint("source", "source_id", name="uq_fires_source"),
        CheckConstraint("source IN ('nbac', 'cnfdb')", name="ck_fires_source"),
        CheckConstraint("end_date >= start_date", name="ck_fires_dates"),
        Index("ix_fires_geom", "geom", postgresql_using="gist"),
        Index("ix_fires_year", "year"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source: Mapped[str]
    source_id: Mapped[str]
    source_version: Mapped[str | None]
    cnfdb_id: Mapped[str | None]
    name: Mapped[str | None]
    year: Mapped[int]
    start_date: Mapped[date | None]
    start_source: Mapped[str | None]
    end_date: Mapped[date | None]
    end_source: Mapped[str | None]
    dates_disagree: Mapped[bool]
    area_ha: Mapped[float]
    prescribed: Mapped[bool]
    ecozone: Mapped[str]
    geom: Mapped[Any] = mapped_column(Geometry("GEOMETRY", srid=4326, spatial_index=False))

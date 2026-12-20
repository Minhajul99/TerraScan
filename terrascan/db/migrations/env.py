"""Alembic entry point. A caller (the tests) may pass its own connection."""

from alembic import context
from sqlalchemy import Connection

from terrascan.db.engine import create_db_engine
from terrascan.db.models import Base


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


given = context.config.attributes.get("connection")
if given is not None:
    migrate(given)
else:
    with create_db_engine().connect() as own:
        migrate(own)

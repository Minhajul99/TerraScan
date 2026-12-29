"""City, province or state, and country in the profile (ADR 0037)."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

PLACES = ("city", "state", "country")


def upgrade() -> None:
    # The rights on the table also hold for new columns.
    for name in PLACES:
        op.add_column("user_details", sa.Column(name, sa.String))
        op.create_check_constraint(
            f"ck_user_details_{name}", "user_details", f"length({name}) BETWEEN 1 AND 128"
        )


def downgrade() -> None:
    for name in PLACES:
        op.drop_column("user_details", name)  # and its constraint

"""What a user may add to their profile (ADR 0037)."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_details",
        sa.Column(
            "user_id",
            sa.Uuid,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("birthday", sa.Date),
        sa.Column("phone", sa.String),
        sa.Column("picture", sa.LargeBinary),
        sa.CheckConstraint("birthday >= '1900-01-01'", name="ck_user_details_birthday"),
        sa.CheckConstraint("length(phone) BETWEEN 5 AND 25", name="ck_user_details_phone"),
        sa.CheckConstraint("length(picture) <= 100000", name="ck_user_details_picture"),
    )
    # The worker gets no right at all.
    op.execute("GRANT SELECT, INSERT, UPDATE ON user_details TO terrascan_api")
    op.execute("ALTER TABLE user_details OWNER TO terrascan_migrate")


def downgrade() -> None:
    op.drop_table("user_details")

"""Before and after photos, and the PyTorch weights for Grad-CAM (T-7.5, T-7.8, ADR 0027)."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

PHOTOS = ("before_path", "after_path")


def upgrade() -> None:
    for table in ("tile_results", "results"):
        for name in PHOTOS:
            op.add_column(table, sa.Column(name, sa.String))
    op.add_column("model_versions", sa.Column("weights_sha256", sa.String))
    op.create_check_constraint(
        "ck_model_versions_weights_sha256", "model_versions", "weights_sha256 ~ '^[0-9a-f]{64}$'"
    )


def downgrade() -> None:
    op.drop_column("model_versions", "weights_sha256")
    for table in ("results", "tile_results"):
        for name in PHOTOS:
            op.drop_column(table, name)

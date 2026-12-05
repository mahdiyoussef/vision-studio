"""Persist reserved holdout ratios for immutable dataset versions."""

import sqlalchemy as sa
from alembic import op

revision = "017_dataset_holdout_ratio"
down_revision = "016_workflow_intake"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("dataset_versions"):
        return
    columns = {column["name"] for column in inspector.get_columns("dataset_versions")}
    if "holdout_ratio" not in columns:
        op.add_column(
            "dataset_versions",
            sa.Column("holdout_ratio", sa.Float(), nullable=False, server_default="0"),
        )


def downgrade():
    if sa.inspect(op.get_bind()).has_table("dataset_versions"):
        op.drop_column("dataset_versions", "holdout_ratio")

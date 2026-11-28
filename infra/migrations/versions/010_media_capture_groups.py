"""Preserve image sequence groups when creating dataset splits."""

import sqlalchemy as sa
from alembic import op

revision = "010_media_capture_groups"
down_revision = "009_project_label_retirements"
branch_labels = None
depends_on = None


def upgrade():
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("media_assets")}
    if "capture_group" not in existing:
        op.add_column("media_assets", sa.Column("capture_group", sa.String(100)))


def downgrade():
    op.drop_column("media_assets", "capture_group")

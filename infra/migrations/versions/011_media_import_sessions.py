"""Persist staged image imports so a later session can resume them."""

import sqlalchemy as sa
from alembic import op

revision = "011_media_import_sessions"
down_revision = "010_media_capture_groups"
branch_labels = None
depends_on = None


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("media_import_sessions"):
        op.create_table(
            "media_import_sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("entries", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_media_import_sessions_project_id", "media_import_sessions", ["project_id"])


def downgrade():
    op.drop_table("media_import_sessions")

"""Store project recipe IDs and staged dataset intake receipts."""

import sqlalchemy as sa
from alembic import op

revision = "016_workflow_intake"
down_revision = "015_media_geo_references"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "recipe_id" not in {column["name"] for column in inspector.get_columns("projects")}:
        op.add_column("projects", sa.Column("recipe_id", sa.String(32), nullable=True))
    if "receipt" not in {column["name"] for column in inspector.get_columns("media_import_sessions")}:
        op.add_column("media_import_sessions", sa.Column("receipt", sa.JSON(), nullable=True))
    if "source_metadata" not in {column["name"] for column in inspector.get_columns("media_geo_references")}:
        op.add_column("media_geo_references", sa.Column("source_metadata", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("media_geo_references", "source_metadata")
    op.drop_column("media_import_sessions", "receipt")
    op.drop_column("projects", "recipe_id")

"""Keep rule versions and dismissal reasons with annotation quality flags."""

import sqlalchemy as sa
from alembic import op

revision = "012_quality_rule_versions"
down_revision = "011_media_import_sessions"
branch_labels = None
depends_on = None

COLUMNS = (
    sa.Column("rule_version", sa.Integer(), nullable=False, server_default="1"),
    sa.Column("issue_signature", sa.String(64)),
    sa.Column("dismissal_reason", sa.Text()),
)


def upgrade():
    inspector = sa.inspect(op.get_bind())
    # Older Alembic-only catalogs create this table in the API lifespan.
    if not inspector.has_table("lint_flags"):
        return
    existing = {column["name"] for column in inspector.get_columns("lint_flags")}
    for column in COLUMNS:
        if column.name not in existing:
            op.add_column("lint_flags", column)


def downgrade():
    if sa.inspect(op.get_bind()).has_table("lint_flags"):
        for column in reversed(COLUMNS):
            op.drop_column("lint_flags", column.name)

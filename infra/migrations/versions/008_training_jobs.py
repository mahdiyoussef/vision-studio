"""Persist training job leases and resumable progress events."""

import sqlalchemy as sa
from alembic import op

revision = "008_training_jobs"
down_revision = "007_training_recipe_snapshots"
branch_labels = None
depends_on = None

JOB_COLUMNS = (
    sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
    sa.Column("worker_token", sa.String(36)),
    sa.Column("lease_expires_at", sa.Integer()),
)


def upgrade():
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("training_runs")}
    for column in JOB_COLUMNS:
        if column.name not in existing:
            op.add_column("training_runs", column)
    if not inspector.has_table("training_events"):
        op.create_table(
            "training_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("training_run_id", sa.String(36), sa.ForeignKey("training_runs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
        )
        op.create_index("ix_training_events_training_run_id", "training_events", ["training_run_id"])


def downgrade():
    op.drop_table("training_events")
    for column in reversed(JOB_COLUMNS):
        op.drop_column("training_runs", column.name)

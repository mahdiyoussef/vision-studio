"""Retain an audit record for merged and retired project labels."""

import sqlalchemy as sa
from alembic import op

revision = "009_project_label_retirements"
down_revision = "008_training_jobs"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("project_class_retirements"):
        return
    op.create_table(
        "project_class_retirements",
        sa.Column("source_id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_name", sa.String(100), nullable=False),
        sa.Column("destination_id", sa.String(36)),
        sa.Column("destination_name", sa.String(100)),
        sa.Column("annotation_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_project_class_retirements_project_id", "project_class_retirements", ["project_id"])


def downgrade():
    op.drop_table("project_class_retirements")

"""Keep a history of decisions tied to saved annotation revisions."""

import sqlalchemy as sa
from alembic import op

revision = "006_annotation_review_history"
down_revision = "005_training_execution_mode"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("annotation_review_decisions"):
        return
    op.create_table(
        "annotation_review_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("media_id", sa.String(36), sa.ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("annotation_revision", sa.String(66), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("reviewer_name", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    for column in ("project_id", "media_id"):
        op.create_index(f"ix_annotation_review_decisions_{column}", "annotation_review_decisions", [column])


def downgrade():
    op.drop_table("annotation_review_decisions")

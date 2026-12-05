"""Preserve the exact augmentation recipe selected for a run."""

import sqlalchemy as sa
from alembic import op

revision = "007_training_recipe_snapshots"
down_revision = "006_annotation_review_history"
branch_labels = None
depends_on = None


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("training_recipe_snapshots"):
        op.create_table(
            "training_recipe_snapshots",
            sa.Column("training_run_id", sa.String(36), sa.ForeignKey("training_runs.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("recipe", sa.JSON(), nullable=False),
        )


def downgrade():
    op.drop_table("training_recipe_snapshots")

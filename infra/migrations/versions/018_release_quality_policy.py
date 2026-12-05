"""Persist project release budgets and promotion evidence."""

import sqlalchemy as sa
from alembic import op

revision = "018_release_quality_policy"
down_revision = "017_dataset_holdout_ratio"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("projects"):
        columns = {column["name"] for column in inspector.get_columns("projects")}
        if "release_policy" not in columns:
            op.add_column(
                "projects",
                sa.Column(
                    "release_policy",
                    sa.JSON(),
                    nullable=False,
                    server_default="{}",
                ),
            )
    if inspector.has_table("model_stage_changes"):
        columns = {
            column["name"]
            for column in inspector.get_columns("model_stage_changes")
        }
        if "release_evidence" not in columns:
            op.add_column(
                "model_stage_changes",
                sa.Column("release_evidence", sa.JSON(), nullable=True),
            )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("model_stage_changes"):
        columns = {
            column["name"]
            for column in inspector.get_columns("model_stage_changes")
        }
        if "release_evidence" in columns:
            op.drop_column(
                "model_stage_changes",
                "release_evidence",
            )
    if inspector.has_table("projects"):
        columns = {
            column["name"]
            for column in inspector.get_columns("projects")
        }
        if "release_policy" in columns:
            op.drop_column("projects", "release_policy")

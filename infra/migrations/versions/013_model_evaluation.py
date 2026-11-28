"""Store measured evaluation provenance and model stage history."""

import sqlalchemy as sa
from alembic import op

revision = "013_model_evaluation"
down_revision = "012_quality_rule_versions"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    # Alembic-only catalogs initialize the registry and benchmarks at API startup.
    if not all(inspector.has_table(table) for table in ("benchmark_results", "model_versions")):
        return
    if not inspector.has_table("model_evaluations"):
        op.create_table(
            "model_evaluations",
            sa.Column("benchmark_id", sa.String(36), sa.ForeignKey("benchmark_results.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("dataset_sha256", sa.String(64), nullable=False),
            sa.Column("checkpoint_sha256", sa.String(64), nullable=False),
            sa.Column("artifact_sha256", sa.String(64), nullable=False),
            sa.Column("artifact_path", sa.Text(), nullable=False),
            sa.Column("report", sa.JSON(), nullable=False),
        )
    if not inspector.has_table("model_stage_changes"):
        op.create_table(
            "model_stage_changes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("model_id", sa.String(36), sa.ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("replaced_model_id", sa.String(36), sa.ForeignKey("model_versions.id", ondelete="SET NULL")),
            sa.Column("evaluation_id", sa.String(36), sa.ForeignKey("model_evaluations.benchmark_id", ondelete="SET NULL")),
            sa.Column("from_stage", sa.String(50)),
            sa.Column("to_stage", sa.String(50)),
            sa.Column("action", sa.String(20), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_model_stage_changes_model_id", "model_stage_changes", ["model_id"])


def downgrade():
    inspector = sa.inspect(op.get_bind())
    for table in ("model_stage_changes", "model_evaluations"):
        if inspector.has_table(table):
            op.drop_table(table)

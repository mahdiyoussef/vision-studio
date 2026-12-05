"""Preserve training execution mode and treat existing rows as unverified."""
from alembic import op
import sqlalchemy as sa

revision = "005_training_execution_mode"
down_revision = "004_training_runs"
branch_labels = None
depends_on = None


def upgrade():
    # The local app can have upgraded its create_all database at startup.
    if "execution_mode" not in {column["name"] for column in sa.inspect(op.get_bind()).get_columns("training_runs")}:
        op.add_column("training_runs", sa.Column("execution_mode", sa.String(10), nullable=False, server_default="unknown"))


def downgrade():
    op.drop_column("training_runs", "execution_mode")

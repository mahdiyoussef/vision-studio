"""004_training_runs

Revision ID: 004_training_runs
Revises: 003_augmentation
Create Date: 2026-08-09
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '004_training_runs'
down_revision: Union[str, None] = '003_augmentation'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'training_runs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('augmentation_recipe_id', sa.String(length=36), nullable=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('model_variant', sa.String(length=100), nullable=False, server_default='yolov8n.pt'),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='queued'),
        sa.Column('config_yaml', sa.Text(), nullable=False),
        sa.Column('metrics_history', sa.JSON(), nullable=False),
        sa.Column('checkpoint_path', sa.String(length=512), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['augmentation_recipe_id'], ['augmentation_recipes.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('training_runs')

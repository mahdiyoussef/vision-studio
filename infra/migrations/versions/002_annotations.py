"""annotations schema migration

Revision ID: 002_annotations
Revises: 001_baseline
Create Date: 2026-08-09 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '002_annotations'
down_revision: Union[str, None] = '001_baseline'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'annotations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('media_id', sa.String(length=36), nullable=False),
        sa.Column('project_class_id', sa.String(length=36), nullable=False),
        sa.Column('annotation_type', sa.String(length=50), nullable=False),
        sa.Column('coordinates', sa.JSON(), nullable=False),
        sa.Column('bbox', sa.JSON(), nullable=False),
        sa.Column('area', sa.Float(), nullable=False),
        sa.Column('is_model_generated', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['media_id'], ['media_assets.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_class_id'], ['project_classes.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('annotations')

"""Store north-up image extents in WGS84."""

import sqlalchemy as sa
from alembic import op

revision = "015_media_geo_references"
down_revision = "014_inference_jobs"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("media_geo_references"):
        return
    op.create_table(
        "media_geo_references",
        sa.Column("media_id", sa.String(36), sa.ForeignKey("media_assets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("west", sa.Float(), nullable=False),
        sa.Column("south", sa.Float(), nullable=False),
        sa.Column("east", sa.Float(), nullable=False),
        sa.Column("north", sa.Float(), nullable=False),
        sa.CheckConstraint("-180 <= west AND west < east AND east <= 180", name="ck_geo_longitudes"),
        sa.CheckConstraint("-90 <= south AND south < north AND north <= 90", name="ck_geo_latitudes"),
    )


def downgrade():
    op.drop_table("media_geo_references")

"""migrate_beds_placements_to_inches_coords

Revision ID: 783b7eac7150
Revises: d6a60869882b
Create Date: 2026-06-29 18:14:59.173548

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '783b7eac7150'
down_revision: Union[str, Sequence[str], None] = 'd6a60869882b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Disable FK checks so batch mode can drop/recreate tables while cross-table
    # references are still active (mirrors the pattern in 694107b5b327).
    op.execute(sa.text("PRAGMA foreign_keys = OFF"))

    # ── beds ──────────────────────────────────────────────────────────────────
    # Phase 1: add inch columns with server_defaults to backfill existing rows,
    # and create the two CHECK constraints in the same table recreation.
    with op.batch_alter_table('beds', schema=None) as batch_op:
        batch_op.add_column(sa.Column('width_inches', sa.Float(), server_default=sa.text('48'), nullable=False))
        batch_op.add_column(sa.Column('height_inches', sa.Float(), server_default=sa.text('48'), nullable=False))
        batch_op.add_column(sa.Column('x_inches', sa.Float(), server_default=sa.text('0'), nullable=False))
        batch_op.add_column(sa.Column('y_inches', sa.Float(), server_default=sa.text('0'), nullable=False))
        batch_op.create_check_constraint('ck_bed_width_positive', 'width_inches > 0')
        batch_op.create_check_constraint('ck_bed_height_positive', 'height_inches > 0')

    # Phase 2: drop server_default on width/height — future inserts must supply
    # real values. x/y keep server_default='0', matching the model's Python default.
    with op.batch_alter_table('beds', schema=None) as batch_op:
        batch_op.alter_column('width_inches', existing_type=sa.Float(), server_default=None, nullable=False)
        batch_op.alter_column('height_inches', existing_type=sa.Float(), server_default=None, nullable=False)

    # ── plant_placements ──────────────────────────────────────────────────────
    # Phase 1: drop the grid constraint + columns, add inch columns with backfill
    # defaults, and create three CHECK constraints — all in one table recreation.
    with op.batch_alter_table('plant_placements', schema=None) as batch_op:
        batch_op.drop_constraint('uq_placement_position', type_='unique')
        batch_op.drop_column('grid_row')
        batch_op.drop_column('grid_col')
        batch_op.add_column(sa.Column('x_inches', sa.Float(), server_default=sa.text('0'), nullable=False))
        batch_op.add_column(sa.Column('y_inches', sa.Float(), server_default=sa.text('0'), nullable=False))
        batch_op.add_column(sa.Column('width_inches', sa.Float(), server_default=sa.text('12'), nullable=False))
        batch_op.add_column(sa.Column('height_inches', sa.Float(), server_default=sa.text('12'), nullable=False))
        batch_op.add_column(sa.Column('shape', sa.String(length=20), server_default=sa.text("'rectangle'"), nullable=False))
        batch_op.create_check_constraint('ck_placement_shape', "shape IN ('rectangle', 'circle')")
        batch_op.create_check_constraint('ck_placement_width_positive', 'width_inches > 0')
        batch_op.create_check_constraint('ck_placement_height_positive', 'height_inches > 0')

    # Phase 2: drop server_default on width/height. x/y/shape keep theirs.
    with op.batch_alter_table('plant_placements', schema=None) as batch_op:
        batch_op.alter_column('width_inches', existing_type=sa.Float(), server_default=None, nullable=False)
        batch_op.alter_column('height_inches', existing_type=sa.Float(), server_default=None, nullable=False)

    op.execute(sa.text("PRAGMA foreign_keys = ON"))


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(sa.text("PRAGMA foreign_keys = OFF"))

    # ── plant_placements ──────────────────────────────────────────────────────
    # Drop all new inch columns (and their CHECK constraints, dropped implicitly
    # when the table is recreated without them). Add back grid_row/grid_col with
    # server_default='0' so existing rows satisfy NOT NULL, then restore the
    # unique constraint.
    # NOTE: if multiple placements share the same bed_id, all will land at (0,0)
    # after downgrade, which violates the unique constraint. Downgrade is only
    # safe on databases with at most one placement per bed.
    with op.batch_alter_table('plant_placements', schema=None) as batch_op:
        batch_op.drop_column('shape')
        batch_op.drop_column('height_inches')
        batch_op.drop_column('width_inches')
        batch_op.drop_column('y_inches')
        batch_op.drop_column('x_inches')
        batch_op.add_column(sa.Column('grid_row', sa.Integer(), server_default=sa.text('0'), nullable=False))
        batch_op.add_column(sa.Column('grid_col', sa.Integer(), server_default=sa.text('0'), nullable=False))
        batch_op.create_unique_constraint('uq_placement_position', ['bed_id', 'grid_row', 'grid_col'])

    # ── beds ──────────────────────────────────────────────────────────────────
    with op.batch_alter_table('beds', schema=None) as batch_op:
        batch_op.drop_column('y_inches')
        batch_op.drop_column('x_inches')
        batch_op.drop_column('height_inches')
        batch_op.drop_column('width_inches')

    op.execute(sa.text("PRAGMA foreign_keys = ON"))

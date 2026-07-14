"""backfill plant heat sensitive

Revision ID: 431e375d40c7
Revises: 4db54b5f92e1
Create Date: 2026-07-13 22:21:58.668086

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '431e375d40c7'
down_revision: Union[str, Sequence[str], None] = '4db54b5f92e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Data only: no schema changes — heat_sensitive column added in 4db54b5f92e1."""
    # Set heat_sensitive=1 for plants that bolt, stress, or perform poorly in heat.
    # Existing rows got server_default=0 (tolerant) when the column was added;
    # correct the ones that are heat-sensitive. AUTHOR-DEFINED judgment call,
    # mirrors the assignments in app/seed/plants.py.
    _heat_sensitive = [
        'Spinach', 'Lettuce', 'Peppers', 'Tomatoes', 'Beets',
        'Runner Beans', 'Green Beans', 'Radish', 'Nasturtiums', 'Peas',
    ]
    for name in _heat_sensitive:
        op.execute(
            sa.text("UPDATE plants SET heat_sensitive = 1 WHERE name = :n").bindparams(n=name)
        )


def downgrade() -> None:
    """Data only: revert backfilled rows to the column's default (0)."""
    _heat_sensitive = [
        'Spinach', 'Lettuce', 'Peppers', 'Tomatoes', 'Beets',
        'Runner Beans', 'Green Beans', 'Radish', 'Nasturtiums', 'Peas',
    ]
    for name in _heat_sensitive:
        op.execute(
            sa.text("UPDATE plants SET heat_sensitive = 0 WHERE name = :n").bindparams(n=name)
        )

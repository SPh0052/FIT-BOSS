"""baseline

Revision ID: b8fc4c01aab1
Revises: 56cbeedf8f6e
Create Date: 2026-01-30 16:22:16.076069

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b8fc4c01aab1'
down_revision: Union[str, Sequence[str], None] = '56cbeedf8f6e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass

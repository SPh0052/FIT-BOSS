"""change muscle_activity to integer

Revision ID: aeb854b8e222
Revises: 7d9874839319
Create Date: 2026-02-02 03:09:51.497728

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = 'aeb854b8e222'
down_revision: Union[str, Sequence[str], None] = '7d9874839319'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1. 기존 JSON 컬럼 드롭
    op.drop_column('health_logs', 'muscle_activity')

    # 2. 새 Integer 컬럼 생성
    op.add_column('health_logs', sa.Column('muscle_activity', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    # 1. Integer 컬럼 드롭
    op.drop_column('health_logs', 'muscle_activity')

    # 2. JSON 컬럼 복원
    op.add_column('health_logs', sa.Column('muscle_activity', mysql.JSON(), nullable=True))

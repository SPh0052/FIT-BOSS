"""add accuracy_score to health_logs

Revision ID: c3f5a7b12345
Revises: aeb854b8e222
Create Date: 2026-02-02 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'c3f5a7b12345'
down_revision: Union[str, Sequence[str], None] = 'aeb854b8e222'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # accuracy_score 컬럼 추가 (자세 정확도 0-100)
    op.add_column('health_logs', sa.Column('accuracy_score', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    # accuracy_score 컬럼 삭제
    op.drop_column('health_logs', 'accuracy_score')

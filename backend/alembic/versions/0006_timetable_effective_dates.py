"""add effective_from and effective_until to timetable_entries

Revision ID: 0006_timetable_effective_dates
Revises: 0005_timetable_subject_att
Create Date: 2026-12-03 23:32:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0006_timetable_effective_dates'
down_revision: Union[str, None] = '0005_timetable_subject_att'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('timetable_entries', sa.Column('effective_from', sa.Date(), nullable=True))
    op.add_column('timetable_entries', sa.Column('effective_until', sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column('timetable_entries', 'effective_until')
    op.drop_column('timetable_entries', 'effective_from')

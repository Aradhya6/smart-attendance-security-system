"""add session_type and allow nullable faculty_id for elective slots

Revision ID: 0007_session_type_faculty
Revises: 0006_timetable_effective_dates
Create Date: 2026-12-03 23:58:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0007_session_type_faculty'
down_revision: Union[str, None] = '0006_timetable_effective_dates'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('timetable_entries', 'faculty_id', existing_type=sa.UUID(), nullable=True)
    op.add_column(
        'timetable_entries',
        sa.Column('session_type', sa.String(length=16), nullable=False, server_default=sa.text("'LECTURE'")),
    )
    op.create_check_constraint(
        'chk_tt_session_type',
        'timetable_entries',
        "session_type IN ('LECTURE', 'LAB', 'TUTORIAL', 'PROJECT', 'ELECTIVE')",
    )

    op.alter_column('lecture_sessions', 'original_faculty_id', existing_type=sa.UUID(), nullable=True)
    op.alter_column('lecture_sessions', 'actual_faculty_id', existing_type=sa.UUID(), nullable=True)
    op.add_column(
        'lecture_sessions',
        sa.Column('session_type', sa.String(length=16), nullable=False, server_default=sa.text("'LECTURE'")),
    )
    op.create_check_constraint(
        'chk_ls_session_type',
        'lecture_sessions',
        "session_type IN ('LECTURE', 'LAB', 'TUTORIAL', 'PROJECT', 'ELECTIVE')",
    )


def downgrade() -> None:
    op.drop_constraint('chk_ls_session_type', 'lecture_sessions', type_='check')
    op.drop_column('lecture_sessions', 'session_type')
    op.alter_column('lecture_sessions', 'actual_faculty_id', existing_type=sa.UUID(), nullable=False)
    op.alter_column('lecture_sessions', 'original_faculty_id', existing_type=sa.UUID(), nullable=False)

    op.drop_constraint('chk_tt_session_type', 'timetable_entries', type_='check')
    op.drop_column('timetable_entries', 'session_type')
    op.alter_column('timetable_entries', 'faculty_id', existing_type=sa.UUID(), nullable=False)

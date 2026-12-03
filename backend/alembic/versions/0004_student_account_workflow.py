"""add must_change_password to users and uvu_student_id_seq

Revision ID: 0004_student_account_workflow
Revises: 0003_password_reset_otps
Create Date: 2026-12-03 21:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0004_student_account_workflow'
down_revision: Union[str, None] = '0003_password_reset_otps'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column(
            'must_change_password',
            sa.Boolean(),
            nullable=False,
            server_default=sa.text('false'),
        ),
    )
    op.execute(sa.text('CREATE SEQUENCE IF NOT EXISTS uvu_student_id_seq START WITH 1 INCREMENT BY 1'))


def downgrade() -> None:
    op.execute(sa.text('DROP SEQUENCE IF EXISTS uvu_student_id_seq'))
    op.drop_column('users', 'must_change_password')

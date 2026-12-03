"""add SECURITY and STUDENT roles plus users.student_id link

Revision ID: 0002_signup_roles
Revises: 0001_initial
Create Date: 2026-12-03 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002_signup_roles'
down_revision: Union[str, None] = '0001_initial'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint('chk_users_role', 'users', type_='check')
    op.create_check_constraint(
        'chk_users_role',
        'users',
        "role IN ('ADMIN', 'OPERATOR', 'SECURITY', 'STUDENT')",
    )
    op.add_column('users', sa.Column('student_id', sa.UUID(), nullable=True))
    op.create_unique_constraint('uq_users_student_id', 'users', ['student_id'])
    op.create_foreign_key(
        'fk_users_student_id',
        'users',
        'students',
        ['student_id'],
        ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    op.drop_constraint('fk_users_student_id', 'users', type_='foreignkey')
    op.drop_constraint('uq_users_student_id', 'users', type_='unique')
    op.drop_column('users', 'student_id')
    op.drop_constraint('chk_users_role', 'users', type_='check')
    op.create_check_constraint(
        'chk_users_role',
        'users',
        "role IN ('ADMIN', 'OPERATOR')",
    )


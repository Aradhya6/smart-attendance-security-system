"""add password_reset_otps table

Revision ID: 0003_password_reset_otps
Revises: 0002_signup_roles
Create Date: 2026-12-03 18:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0003_password_reset_otps'
down_revision: Union[str, None] = '0002_signup_roles'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'password_reset_otps',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('otp_hash', sa.String(length=128), nullable=False),
        sa.Column('otp_salt', sa.String(length=64), nullable=False),
        sa.Column('reset_token_hash', sa.String(length=128), nullable=True),
        sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'idx_pwd_reset_email_created',
        'password_reset_otps',
        [sa.text('lower(email)'), sa.text('created_at DESC')],
    )
    op.create_index(
        'idx_pwd_reset_user_created',
        'password_reset_otps',
        ['user_id', sa.text('created_at DESC')],
    )


def downgrade() -> None:
    op.drop_index('idx_pwd_reset_user_created', table_name='password_reset_otps')
    op.drop_index('idx_pwd_reset_email_created', table_name='password_reset_otps')
    op.drop_table('password_reset_otps')

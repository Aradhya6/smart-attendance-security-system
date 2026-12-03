"""add timetable, faculty, subject, lecture sessions, schedule changes, and attendance links

Revision ID: 0005_timetable_subject_att
Revises: 0004_student_account_workflow
Create Date: 2026-12-03 22:08:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0005_timetable_subject_att'
down_revision: Union[str, None] = '0004_student_account_workflow'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Update users.role check constraint to include FACULTY
    op.drop_constraint('chk_users_role', 'users', type_='check')
    op.create_check_constraint(
        'chk_users_role',
        'users',
        "role IN ('ADMIN', 'OPERATOR', 'SECURITY', 'STUDENT', 'FACULTY')",
    )

    # 2. Add section to students
    op.add_column(
        'students',
        sa.Column('section', sa.String(length=16), nullable=False, server_default=sa.text("'A'")),
    )

    # 3. Faculty table
    op.create_table(
        'faculty',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('faculty_code', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('department', sa.String(length=80), nullable=False),
        sa.Column('designation', sa.String(length=80), nullable=True),
        sa.Column('user_id', sa.UUID(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email'),
        sa.UniqueConstraint('faculty_code'),
        sa.UniqueConstraint('user_id'),
    )

    # 4. Subjects table
    op.create_table(
        'subjects',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('code', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('department', sa.String(length=80), nullable=False),
        sa.Column('year', sa.SmallInteger(), nullable=False),
        sa.Column('semester', sa.SmallInteger(), server_default=sa.text('1'), nullable=False),
        sa.Column('credits', sa.SmallInteger(), server_default=sa.text('3'), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('year BETWEEN 1 AND 8', name='chk_subjects_year'),
        sa.CheckConstraint('semester BETWEEN 1 AND 16', name='chk_subjects_semester'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_index('idx_subjects_dept_year_sem', 'subjects', ['department', 'year', 'semester'])

    # 5. Student Subject Enrollments
    op.create_table(
        'student_subject_enrollments',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('student_id', sa.UUID(), nullable=False),
        sa.Column('subject_id', sa.UUID(), nullable=False),
        sa.Column('section', sa.String(length=16), server_default=sa.text("'A'"), nullable=False),
        sa.Column('semester', sa.SmallInteger(), server_default=sa.text('1'), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['student_id'], ['students.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('student_id', 'subject_id', name='uq_student_subject_enrollment'),
    )
    op.create_index('idx_sse_student', 'student_subject_enrollments', ['student_id'])
    op.create_index('idx_sse_subject', 'student_subject_enrollments', ['subject_id'])

    # 6. Timetable Entries
    op.create_table(
        'timetable_entries',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('subject_id', sa.UUID(), nullable=False),
        sa.Column('faculty_id', sa.UUID(), nullable=False),
        sa.Column('classroom', sa.String(length=80), nullable=False),
        sa.Column('camera_id', sa.UUID(), nullable=True),
        sa.Column('department', sa.String(length=80), nullable=False),
        sa.Column('year', sa.SmallInteger(), nullable=False),
        sa.Column('section', sa.String(length=16), server_default=sa.text("'A'"), nullable=False),
        sa.Column('semester', sa.SmallInteger(), server_default=sa.text('1'), nullable=False),
        sa.Column('day_of_week', sa.SmallInteger(), nullable=False),
        sa.Column('lecture_number', sa.SmallInteger(), server_default=sa.text('1'), nullable=False),
        sa.Column('start_time', sa.Time(), nullable=False),
        sa.Column('end_time', sa.Time(), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('day_of_week BETWEEN 0 AND 6', name='chk_tt_day_of_week'),
        sa.CheckConstraint('lecture_number BETWEEN 1 AND 12', name='chk_tt_lecture_number'),
        sa.CheckConstraint('end_time > start_time', name='chk_tt_time_order'),
        sa.CheckConstraint('year BETWEEN 1 AND 8', name='chk_tt_year'),
        sa.CheckConstraint('semester BETWEEN 1 AND 16', name='chk_tt_semester'),
        sa.ForeignKeyConstraint(['camera_id'], ['cameras.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['faculty_id'], ['faculty.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_tt_cohort_day', 'timetable_entries', ['department', 'year', 'section', 'day_of_week'])
    op.create_index('idx_tt_faculty_day', 'timetable_entries', ['faculty_id', 'day_of_week'])
    op.create_index('idx_tt_camera', 'timetable_entries', ['camera_id'])

    # 7. Lecture Sessions
    op.create_table(
        'lecture_sessions',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('timetable_entry_id', sa.UUID(), nullable=False),
        sa.Column('subject_id', sa.UUID(), nullable=False),
        sa.Column('original_faculty_id', sa.UUID(), nullable=False),
        sa.Column('actual_faculty_id', sa.UUID(), nullable=False),
        sa.Column('classroom', sa.String(length=80), nullable=False),
        sa.Column('camera_id', sa.UUID(), nullable=True),
        sa.Column('department', sa.String(length=80), nullable=False),
        sa.Column('year', sa.SmallInteger(), nullable=False),
        sa.Column('section', sa.String(length=16), nullable=False),
        sa.Column('lecture_date', sa.Date(), nullable=False),
        sa.Column('original_date', sa.Date(), nullable=False),
        sa.Column('lecture_number', sa.SmallInteger(), nullable=False),
        sa.Column('start_time', sa.Time(), nullable=False),
        sa.Column('end_time', sa.Time(), nullable=False),
        sa.Column('original_start_time', sa.Time(), nullable=False),
        sa.Column('original_end_time', sa.Time(), nullable=False),
        sa.Column('session_label', sa.String(length=128), nullable=False),
        sa.Column('status', sa.String(length=16), server_default=sa.text("'SCHEDULED'"), nullable=False),
        sa.Column('cancellation_reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(
            "status IN ('SCHEDULED', 'SUBSTITUTED', 'RESCHEDULED', 'CANCELLED', 'COMPLETED')",
            name='chk_lecture_session_status',
        ),
        sa.ForeignKeyConstraint(['actual_faculty_id'], ['faculty.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['camera_id'], ['cameras.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['original_faculty_id'], ['faculty.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['timetable_entry_id'], ['timetable_entries.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('timetable_entry_id', 'original_date', name='uq_lecture_tt_orig_date'),
    )
    op.create_index('idx_lecture_date', 'lecture_sessions', ['lecture_date'])
    op.create_index('idx_lecture_subject_date', 'lecture_sessions', ['subject_id', 'lecture_date'])
    op.create_index('idx_lecture_faculty_date', 'lecture_sessions', ['actual_faculty_id', 'lecture_date'])

    # 8. Schedule Change Requests & Notifications
    op.create_table(
        'schedule_change_requests',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('request_type', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'PENDING_ADMIN'"), nullable=False),
        sa.Column('lecture_session_id', sa.UUID(), nullable=True),
        sa.Column('timetable_entry_id', sa.UUID(), nullable=False),
        sa.Column('target_timetable_entry_id', sa.UUID(), nullable=True),
        sa.Column('requested_by_user_id', sa.UUID(), nullable=True),
        sa.Column('original_faculty_id', sa.UUID(), nullable=True),
        sa.Column('target_faculty_id', sa.UUID(), nullable=True),
        sa.Column('proposed_date', sa.Date(), nullable=True),
        sa.Column('proposed_start_time', sa.Time(), nullable=True),
        sa.Column('proposed_end_time', sa.Time(), nullable=True),
        sa.Column('proposed_classroom', sa.String(length=80), nullable=True),
        sa.Column('original_date', sa.Date(), nullable=True),
        sa.Column('original_start_time', sa.Time(), nullable=True),
        sa.Column('original_end_time', sa.Time(), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('peer_approved', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('peer_responded_by', sa.UUID(), nullable=True),
        sa.Column('peer_responded_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('admin_approved_by', sa.UUID(), nullable=True),
        sa.Column('admin_responded_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(
            "request_type IN ('SWAP', 'SUBSTITUTION', 'CANCELLATION', 'RESCHEDULE')",
            name='chk_scr_request_type',
        ),
        sa.CheckConstraint(
            "status IN ('PENDING_PEER', 'PENDING_ADMIN', 'APPROVED', 'REJECTED', 'CANCELLED')",
            name='chk_scr_status',
        ),
        sa.ForeignKeyConstraint(['admin_approved_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['lecture_session_id'], ['lecture_sessions.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['original_faculty_id'], ['faculty.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['peer_responded_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['requested_by_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['target_faculty_id'], ['faculty.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['target_timetable_entry_id'], ['timetable_entries.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['timetable_entry_id'], ['timetable_entries.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_scr_status', 'schedule_change_requests', ['status'])
    op.create_index('idx_scr_faculty', 'schedule_change_requests', ['original_faculty_id', 'target_faculty_id'])

    op.create_table(
        'schedule_notifications',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('title', sa.String(length=160), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('related_request_id', sa.UUID(), nullable=True),
        sa.Column('is_read', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['related_request_id'], ['schedule_change_requests.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_snotif_user_read', 'schedule_notifications', ['user_id', 'is_read'])

    # 9. Extend attendance_records for timetable/lecture/subject/faculty linking
    op.alter_column(
        'attendance_records',
        'session_label',
        existing_type=sa.String(length=32),
        type_=sa.String(length=128),
        existing_nullable=False,
    )
    op.add_column('attendance_records', sa.Column('timetable_entry_id', sa.UUID(), nullable=True))
    op.add_column('attendance_records', sa.Column('lecture_session_id', sa.UUID(), nullable=True))
    op.add_column('attendance_records', sa.Column('subject_id', sa.UUID(), nullable=True))
    op.add_column('attendance_records', sa.Column('conducted_by_faculty_id', sa.UUID(), nullable=True))
    op.create_foreign_key(
        'fk_att_timetable_entry', 'attendance_records', 'timetable_entries', ['timetable_entry_id'], ['id'], ondelete='SET NULL'
    )
    op.create_foreign_key(
        'fk_att_lecture_session', 'attendance_records', 'lecture_sessions', ['lecture_session_id'], ['id'], ondelete='SET NULL'
    )
    op.create_foreign_key(
        'fk_att_subject', 'attendance_records', 'subjects', ['subject_id'], ['id'], ondelete='SET NULL'
    )
    op.create_foreign_key(
        'fk_att_conducted_faculty', 'attendance_records', 'faculty', ['conducted_by_faculty_id'], ['id'], ondelete='SET NULL'
    )
    op.create_index('idx_attendance_lecture', 'attendance_records', ['lecture_session_id'])
    op.execute(
        sa.text(
            'CREATE UNIQUE INDEX IF NOT EXISTS uq_att_student_lecture '
            'ON attendance_records (student_id, lecture_session_id) '
            'WHERE lecture_session_id IS NOT NULL'
        )
    )


def downgrade() -> None:
    op.execute(sa.text('DROP INDEX IF EXISTS uq_att_student_lecture'))
    op.drop_index('idx_attendance_lecture', table_name='attendance_records')
    op.drop_constraint('fk_att_conducted_faculty', 'attendance_records', type_='foreignkey')
    op.drop_constraint('fk_att_subject', 'attendance_records', type_='foreignkey')
    op.drop_constraint('fk_att_lecture_session', 'attendance_records', type_='foreignkey')
    op.drop_constraint('fk_att_timetable_entry', 'attendance_records', type_='foreignkey')
    op.drop_column('attendance_records', 'conducted_by_faculty_id')
    op.drop_column('attendance_records', 'subject_id')
    op.drop_column('attendance_records', 'lecture_session_id')
    op.drop_column('attendance_records', 'timetable_entry_id')
    op.alter_column(
        'attendance_records',
        'session_label',
        existing_type=sa.String(length=128),
        type_=sa.String(length=32),
        existing_nullable=False,
    )

    op.drop_index('idx_snotif_user_read', table_name='schedule_notifications')
    op.drop_table('schedule_notifications')
    op.drop_index('idx_scr_faculty', table_name='schedule_change_requests')
    op.drop_index('idx_scr_status', table_name='schedule_change_requests')
    op.drop_table('schedule_change_requests')
    op.drop_index('idx_lecture_faculty_date', table_name='lecture_sessions')
    op.drop_index('idx_lecture_subject_date', table_name='lecture_sessions')
    op.drop_index('idx_lecture_date', table_name='lecture_sessions')
    op.drop_table('lecture_sessions')
    op.drop_index('idx_tt_camera', table_name='timetable_entries')
    op.drop_index('idx_tt_faculty_day', table_name='timetable_entries')
    op.drop_index('idx_tt_cohort_day', table_name='timetable_entries')
    op.drop_table('timetable_entries')
    op.drop_index('idx_sse_subject', table_name='student_subject_enrollments')
    op.drop_index('idx_sse_student', table_name='student_subject_enrollments')
    op.drop_table('student_subject_enrollments')
    op.drop_index('idx_subjects_dept_year_sem', table_name='subjects')
    op.drop_table('subjects')
    op.drop_table('faculty')
    op.drop_column('students', 'section')
    op.drop_constraint('chk_users_role', 'users', type_='check')
    op.create_check_constraint(
        'chk_users_role',
        'users',
        "role IN ('ADMIN', 'OPERATOR', 'SECURITY', 'STUDENT')",
    )

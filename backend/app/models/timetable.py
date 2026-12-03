"""
Timetable, Faculty, Subject, Enrollment, Lecture Session, Schedule Change & Notification Models.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base


class Faculty(Base):
    __tablename__ = "faculty"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    faculty_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    designation: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Subject(Base):
    __tablename__ = "subjects"
    __table_args__ = (
        CheckConstraint("year BETWEEN 1 AND 8", name="chk_subjects_year"),
        CheckConstraint("semester BETWEEN 1 AND 16", name="chk_subjects_semester"),
        Index("idx_subjects_dept_year_sem", "department", "year", "semester"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    semester: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, server_default=text("1"))
    credits: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3, server_default=text("3"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class StudentSubjectEnrollment(Base):
    __tablename__ = "student_subject_enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "subject_id", name="uq_student_subject_enrollment"),
        Index("idx_sse_student", "student_id"),
        Index("idx_sse_subject", "subject_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    section: Mapped[str] = mapped_column(String(16), nullable=False, default="A", server_default=text("'A'"))
    semester: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, server_default=text("1"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class TimetableEntry(Base):
    __tablename__ = "timetable_entries"
    __table_args__ = (
        CheckConstraint("day_of_week BETWEEN 0 AND 6", name="chk_tt_day_of_week"),
        CheckConstraint("lecture_number BETWEEN 1 AND 12", name="chk_tt_lecture_number"),
        CheckConstraint("end_time > start_time", name="chk_tt_time_order"),
        CheckConstraint("year BETWEEN 1 AND 8", name="chk_tt_year"),
        CheckConstraint("semester BETWEEN 1 AND 16", name="chk_tt_semester"),
        CheckConstraint(
            "session_type IN ('LECTURE', 'LAB', 'TUTORIAL', 'PROJECT', 'ELECTIVE')",
            name="chk_tt_session_type",
        ),
        Index("idx_tt_cohort_day", "department", "year", "section", "day_of_week"),
        Index("idx_tt_faculty_day", "faculty_id", "day_of_week"),
        Index("idx_tt_camera", "camera_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    faculty_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("faculty.id", ondelete="RESTRICT"), nullable=True
    )
    session_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="LECTURE", server_default=text("'LECTURE'")
    )
    classroom: Mapped[str] = mapped_column(String(80), nullable=False)
    camera_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True
    )
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    section: Mapped[str] = mapped_column(String(16), nullable=False, default="A", server_default=text("'A'"))
    semester: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, server_default=text("1"))
    day_of_week: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    lecture_number: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, server_default=text("1"))
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    effective_from: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    effective_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class LectureSession(Base):
    __tablename__ = "lecture_sessions"
    __table_args__ = (
        UniqueConstraint("timetable_entry_id", "original_date", name="uq_lecture_tt_orig_date"),
        CheckConstraint(
            "status IN ('SCHEDULED', 'SUBSTITUTED', 'RESCHEDULED', 'CANCELLED', 'COMPLETED')",
            name="chk_lecture_session_status",
        ),
        CheckConstraint(
            "session_type IN ('LECTURE', 'LAB', 'TUTORIAL', 'PROJECT', 'ELECTIVE')",
            name="chk_ls_session_type",
        ),
        Index("idx_lecture_date", "lecture_date"),
        Index("idx_lecture_subject_date", "subject_id", "lecture_date"),
        Index("idx_lecture_faculty_date", "actual_faculty_id", "lecture_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    timetable_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("timetable_entries.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    original_faculty_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("faculty.id", ondelete="RESTRICT"), nullable=True
    )
    actual_faculty_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("faculty.id", ondelete="RESTRICT"), nullable=True
    )
    session_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="LECTURE", server_default=text("'LECTURE'")
    )
    classroom: Mapped[str] = mapped_column(String(80), nullable=False)
    camera_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True
    )
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    section: Mapped[str] = mapped_column(String(16), nullable=False)
    lecture_date: Mapped[date] = mapped_column(Date, nullable=False)
    original_date: Mapped[date] = mapped_column(Date, nullable=False)
    lecture_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    original_start_time: Mapped[time] = mapped_column(Time, nullable=False)
    original_end_time: Mapped[time] = mapped_column(Time, nullable=False)
    session_label: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="SCHEDULED", server_default=text("'SCHEDULED'")
    )
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ScheduleChangeRequest(Base):
    __tablename__ = "schedule_change_requests"
    __table_args__ = (
        CheckConstraint(
            "request_type IN ('SWAP', 'SUBSTITUTION', 'CANCELLATION', 'RESCHEDULE')",
            name="chk_scr_request_type",
        ),
        CheckConstraint(
            "status IN ('PENDING_PEER', 'PENDING_ADMIN', 'APPROVED', 'REJECTED', 'CANCELLED')",
            name="chk_scr_status",
        ),
        Index("idx_scr_status", "status"),
        Index("idx_scr_faculty", "original_faculty_id", "target_faculty_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    request_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING_ADMIN", server_default=text("'PENDING_ADMIN'")
    )
    lecture_session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("lecture_sessions.id", ondelete="SET NULL"), nullable=True
    )
    timetable_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("timetable_entries.id", ondelete="CASCADE"), nullable=False
    )
    target_timetable_entry_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("timetable_entries.id", ondelete="SET NULL"), nullable=True
    )
    requested_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    original_faculty_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True
    )
    target_faculty_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True
    )
    proposed_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    proposed_start_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    proposed_end_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    proposed_classroom: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    original_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    original_start_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    original_end_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    peer_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    peer_responded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    peer_responded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    admin_approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    admin_responded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ScheduleNotification(Base):
    __tablename__ = "schedule_notifications"
    __table_args__ = (Index("idx_snotif_user_read", "user_id", "is_read"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    related_request_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schedule_change_requests.id", ondelete="SET NULL"), nullable=True
    )
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

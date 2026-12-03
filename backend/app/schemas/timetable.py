"""
Pydantic schemas for Timetable, Faculty, Subjects, Schedule Changes, Notifications,
and Subject-Wise Student Attendance.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# Faculty & Subjects
# ============================================================

class FacultyCreate(BaseModel):
    faculty_code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., min_length=3, max_length=255)
    department: str = Field(..., min_length=1, max_length=80)
    designation: Optional[str] = Field(None, max_length=80)
    create_user_account: bool = True
    initial_password: Optional[str] = Field(None, min_length=8, max_length=128)


class FacultyResponse(BaseModel):
    id: uuid.UUID
    faculty_code: str
    name: str
    email: str
    department: str
    designation: Optional[str] = None
    user_id: Optional[uuid.UUID] = None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SubjectCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)
    department: str = Field(..., min_length=1, max_length=80)
    year: int = Field(..., ge=1, le=8)
    semester: int = Field(1, ge=1, le=16)
    credits: int = Field(3, ge=1, le=10)


class SubjectResponse(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    department: str
    year: int
    semester: int
    credits: int
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EnrollmentCreate(BaseModel):
    student_id: uuid.UUID
    subject_id: uuid.UUID
    section: str = Field("A", min_length=1, max_length=16)
    semester: int = Field(1, ge=1, le=16)


class CohortEnrollmentRequest(BaseModel):
    subject_id: uuid.UUID
    department: str
    year: int = Field(..., ge=1, le=8)
    section: str = Field("A", min_length=1, max_length=16)
    semester: int = Field(1, ge=1, le=16)


# ============================================================
# Timetable & Active Lecture
# ============================================================

class TimetableEntryCreate(BaseModel):
    subject_id: uuid.UUID
    faculty_id: Optional[uuid.UUID] = None
    session_type: str = Field("LECTURE", pattern="^(LECTURE|LAB|TUTORIAL|PROJECT|ELECTIVE)$")
    classroom: str = Field(..., min_length=1, max_length=80)
    camera_id: Optional[uuid.UUID] = None
    department: str = Field(..., min_length=1, max_length=80)
    year: int = Field(..., ge=1, le=8)
    section: str = Field("A", min_length=1, max_length=16)
    semester: int = Field(1, ge=1, le=16)
    day_of_week: int = Field(..., ge=0, le=6, description="0=Monday .. 6=Sunday")
    lecture_number: int = Field(1, ge=1, le=12)
    start_time: time
    end_time: time
    effective_from: Optional[date] = None
    effective_until: Optional[date] = None


class TimetableEntryResponse(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    subject_code: str
    subject_name: str
    faculty_id: Optional[uuid.UUID] = None
    faculty_name: str = "TBA"
    faculty_code: str = ""
    session_type: str = "LECTURE"
    classroom: str
    camera_id: Optional[uuid.UUID] = None
    department: str
    year: int
    section: str
    semester: int
    day_of_week: int
    lecture_number: int
    start_time: time
    end_time: time
    effective_from: Optional[date] = None
    effective_until: Optional[date] = None
    is_active: bool


class LectureSessionResponse(BaseModel):
    id: uuid.UUID
    timetable_entry_id: uuid.UUID
    subject_id: uuid.UUID
    subject_code: str
    subject_name: str
    original_faculty_id: Optional[uuid.UUID] = None
    original_faculty_name: str = "TBA"
    actual_faculty_id: Optional[uuid.UUID] = None
    actual_faculty_name: str = "TBA"
    session_type: str = "LECTURE"
    classroom: str
    camera_id: Optional[uuid.UUID] = None
    department: str
    year: int
    section: str
    lecture_date: date
    original_date: date
    lecture_number: int
    start_time: time
    end_time: time
    session_label: str
    status: str
    cancellation_reason: Optional[str] = None


# ============================================================
# Schedule Changes (Swap, Substitution, Cancel, Reschedule)
# ============================================================

class SwapRequestCreate(BaseModel):
    timetable_entry_id: uuid.UUID
    target_timetable_entry_id: uuid.UUID
    lecture_date: date
    reason: Optional[str] = Field(None, max_length=500)


class SubstitutionRequestCreate(BaseModel):
    timetable_entry_id: uuid.UUID
    lecture_date: date
    target_faculty_id: uuid.UUID
    reason: Optional[str] = Field(None, max_length=500)


class CancellationRequestCreate(BaseModel):
    timetable_entry_id: uuid.UUID
    lecture_date: date
    reason: str = Field(..., min_length=3, max_length=500)


class RescheduleRequestCreate(BaseModel):
    timetable_entry_id: uuid.UUID
    lecture_date: date
    proposed_date: date
    proposed_start_time: time
    proposed_end_time: time
    proposed_classroom: Optional[str] = Field(None, max_length=80)
    reason: Optional[str] = Field(None, max_length=500)


class ScheduleChangeDecision(BaseModel):
    approve: bool
    reason: Optional[str] = Field(None, max_length=500)


class ScheduleChangeRequestResponse(BaseModel):
    id: uuid.UUID
    request_type: str
    status: str
    lecture_session_id: Optional[uuid.UUID] = None
    timetable_entry_id: uuid.UUID
    target_timetable_entry_id: Optional[uuid.UUID] = None
    subject_code: Optional[str] = None
    subject_name: Optional[str] = None
    original_faculty_id: Optional[uuid.UUID] = None
    original_faculty_name: Optional[str] = None
    target_faculty_id: Optional[uuid.UUID] = None
    target_faculty_name: Optional[str] = None
    proposed_date: Optional[date] = None
    proposed_start_time: Optional[time] = None
    proposed_end_time: Optional[time] = None
    proposed_classroom: Optional[str] = None
    original_date: Optional[date] = None
    original_start_time: Optional[time] = None
    original_end_time: Optional[time] = None
    reason: Optional[str] = None
    peer_approved: bool
    peer_responded_at: Optional[datetime] = None
    admin_responded_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    created_at: datetime


class ScheduleNotificationResponse(BaseModel):
    id: uuid.UUID
    title: str
    message: str
    related_request_id: Optional[uuid.UUID] = None
    is_read: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ============================================================
# Subject-Wise Student Attendance & Thresholds
# ============================================================

class AttendanceThresholdSettings(BaseModel):
    required_percentage: float = Field(75.0, ge=1.0, le=100.0)
    warning_margin: float = Field(5.0, ge=0.0, le=30.0)


class AcademicCalendarSettings(BaseModel):
    semester_start: Optional[date] = None
    semester_end: Optional[date] = None
    holidays: List[date] = Field(default_factory=list)


class SubjectAttendanceCard(BaseModel):
    subject_id: uuid.UUID
    subject_code: str
    subject_name: str
    faculty_name: str
    total_eligible_lectures: int
    lectures_attended: int
    lectures_missed: int
    late_count: int
    attendance_percentage: float
    status_indicator: str  # GREEN | AMBER | RED
    classes_needed_for_threshold: int
    projected_percentage_if_attended: float


class StudentAttendanceSummaryResponse(BaseModel):
    required_threshold: float
    warning_margin: float
    overall_percentage: float
    total_eligible_lectures: int
    total_attended: int
    total_missed: int
    subjects: List[SubjectAttendanceCard]


class SubjectAttendanceHistoryItem(BaseModel):
    lecture_session_id: uuid.UUID
    lecture_date: date
    subject_id: uuid.UUID
    subject_code: str
    subject_name: str
    start_time: time
    end_time: time
    status: str  # PRESENT | LATE | ABSENT
    marked_at: Optional[datetime] = None
    conducting_faculty_name: str
    original_faculty_name: str
    was_substituted: bool
    classroom: str

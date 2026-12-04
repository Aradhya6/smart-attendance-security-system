"""
Timetable, Faculty Scheduling, Active Lecture Resolution, Notifications,
and Subject-Wise Attendance Calculation Service.
"""
from __future__ import annotations

import math
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import pytz
from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.security import hash_password
from backend.app.models.attendance import AttendanceRecord
from backend.app.models.student import Student
from backend.app.models.system_setting import SystemSetting
from backend.app.models.timetable import (
    Faculty,
    LectureSession,
    ScheduleChangeRequest,
    ScheduleNotification,
    StudentSubjectEnrollment,
    Subject,
    TimetableEntry,
)
from backend.app.models.user import User
from backend.app.schemas.timetable import (
    AcademicCalendarSettings,
    AttendanceThresholdSettings,
    CancellationRequestCreate,
    CohortEnrollmentRequest,
    EnrollmentCreate,
    FacultyCreate,
    LectureSessionResponse,
    RescheduleRequestCreate,
    ScheduleChangeDecision,
    ScheduleChangeRequestResponse,
    StudentAttendanceSummaryResponse,
    SubjectAttendanceCard,
    SubjectAttendanceHistoryItem,
    SubjectCreate,
    SubstitutionRequestCreate,
    SwapRequestCreate,
    TimetableEntryCreate,
    TimetableEntryResponse,
)
from backend.app.services.audit_service import create_audit_log

ATTENDANCE_GRACE_MINUTES = 10


def format_session_label(subject_code: str, department: str, section: str, lecture_date: date, lecture_number: int) -> str:
    return f"{subject_code} | {department}-{section} | {lecture_date.strftime('%d-%m-%Y')} | Lecture {lecture_number}"


def _times_overlap(s1: time, e1: time, s2: time, e2: time) -> bool:
    return s1 < e2 and s2 < e1


def _add_minutes_to_time(t: time, minutes: int) -> time:
    dt = datetime.combine(date(2000, 1, 1), t) + timedelta(minutes=minutes)
    if dt.date() > date(2000, 1, 1):
        return time(23, 59, 59)
    if dt.date() < date(2000, 1, 1):
        return time(0, 0, 0)
    return dt.time()


class TimetableService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Settings: Configurable Attendance Threshold
    # ------------------------------------------------------------------

    def get_attendance_threshold(self) -> AttendanceThresholdSettings:
        row = self.db.get(SystemSetting, "attendance_threshold")
        if row and isinstance(row.value, dict):
            return AttendanceThresholdSettings(
                required_percentage=float(row.value.get("required_percentage", 75.0)),
                warning_margin=float(row.value.get("warning_margin", 5.0)),
            )
        return AttendanceThresholdSettings(required_percentage=75.0, warning_margin=5.0)

    def update_attendance_threshold(
        self, payload: AttendanceThresholdSettings, actor: User
    ) -> AttendanceThresholdSettings:
        row = self.db.get(SystemSetting, "attendance_threshold")
        val = {
            "required_percentage": payload.required_percentage,
            "warning_margin": payload.warning_margin,
        }
        if row is None:
            row = SystemSetting(key="attendance_threshold", value=val, updated_by=actor.id)
            self.db.add(row)
        else:
            row.value = val
            row.updated_by = actor.id
        self.db.commit()
        return payload

    def get_academic_calendar(self) -> AcademicCalendarSettings:
        row = self.db.get(SystemSetting, "academic_calendar")
        if row and isinstance(row.value, dict):
            sem_start = date.fromisoformat(row.value["semester_start"]) if row.value.get("semester_start") else None
            sem_end = date.fromisoformat(row.value["semester_end"]) if row.value.get("semester_end") else None
            holidays = [date.fromisoformat(h) for h in row.value.get("holidays", [])]
            return AcademicCalendarSettings(semester_start=sem_start, semester_end=sem_end, holidays=holidays)
        return AcademicCalendarSettings()

    def update_academic_calendar(
        self, payload: AcademicCalendarSettings, actor: User
    ) -> AcademicCalendarSettings:
        if payload.semester_start and payload.semester_end and payload.semester_end < payload.semester_start:
            raise HTTPException(status_code=400, detail="semester_end cannot be before semester_start.")
        val = {
            "semester_start": payload.semester_start.isoformat() if payload.semester_start else None,
            "semester_end": payload.semester_end.isoformat() if payload.semester_end else None,
            "holidays": sorted({h.isoformat() for h in payload.holidays}),
        }
        row = self.db.get(SystemSetting, "academic_calendar")
        if row is None:
            row = SystemSetting(key="academic_calendar", value=val, updated_by=actor.id)
            self.db.add(row)
        else:
            row.value = val
            row.updated_by = actor.id
        self.db.commit()
        return payload

    # ------------------------------------------------------------------
    # Faculty, Subject & Enrollment CRUD
    # ------------------------------------------------------------------

    def create_faculty(self, data: FacultyCreate, actor: User) -> Faculty:
        code = data.faculty_code.strip().upper()
        email = data.email.strip().lower()
        if self.db.execute(select(Faculty).where(Faculty.faculty_code == code)).scalar_one_or_none():
            raise HTTPException(status_code=409, detail=f"Faculty code '{code}' already exists.")
        if self.db.execute(select(Faculty).where(func.lower(Faculty.email) == email)).scalar_one_or_none():
            raise HTTPException(status_code=409, detail="Faculty email already exists.")

        user_id = None
        if data.create_user_account:
            existing_u = self.db.execute(
                select(User).where((User.username == code) | (func.lower(User.email) == email))
            ).scalar_one_or_none()
            if existing_u:
                raise HTTPException(status_code=409, detail="A user account with this code or email already exists.")
            raw_pw = data.initial_password or code
            user = User(
                username=code,
                email=email,
                password_hash=hash_password(raw_pw),
                role="FACULTY",
                is_active=True,
                must_change_password=data.initial_password is None,
            )
            self.db.add(user)
            self.db.flush()
            user_id = user.id

        faculty = Faculty(
            faculty_code=code,
            name=data.name.strip(),
            email=email,
            department=data.department.strip(),
            designation=data.designation.strip() if data.designation else None,
            user_id=user_id,
            is_active=True,
        )
        self.db.add(faculty)
        self.db.commit()
        self.db.refresh(faculty)
        create_audit_log(
            self.db, action="FACULTY_CREATE", entity_type="FACULTY",
            actor_user_id=actor.id, entity_id=faculty.faculty_code,
            details={"name": faculty.name, "department": faculty.department},
        )
        return faculty

    def list_faculty(self) -> List[Faculty]:
        return list(self.db.execute(select(Faculty).where(Faculty.is_active.is_(True)).order_by(Faculty.name)).scalars().all())

    def create_subject(self, data: SubjectCreate, actor: User) -> Subject:
        code = data.code.strip().upper()
        if self.db.execute(select(Subject).where(Subject.code == code)).scalar_one_or_none():
            raise HTTPException(status_code=409, detail=f"Subject code '{code}' already exists.")
        subj = Subject(
            code=code,
            name=data.name.strip(),
            department=data.department.strip(),
            year=data.year,
            semester=data.semester,
            credits=data.credits,
            is_active=True,
        )
        self.db.add(subj)
        self.db.commit()
        self.db.refresh(subj)
        create_audit_log(
            self.db, action="SUBJECT_CREATE", entity_type="SUBJECT",
            actor_user_id=actor.id, entity_id=subj.code,
            details={"name": subj.name, "department": subj.department, "year": subj.year},
        )
        return subj

    def list_subjects(self, department: Optional[str] = None, year: Optional[int] = None) -> List[Subject]:
        stmt = select(Subject).where(Subject.is_active.is_(True))
        if department:
            stmt = stmt.where(Subject.department == department)
        if year is not None:
            stmt = stmt.where(Subject.year == year)
        return list(self.db.execute(stmt.order_by(Subject.code)).scalars().all())

    def enroll_student(self, data: EnrollmentCreate) -> StudentSubjectEnrollment:
        student = self.db.get(Student, data.student_id)
        subject = self.db.get(Subject, data.subject_id)
        if not student or not subject:
            raise HTTPException(status_code=404, detail="Student or Subject not found.")
        existing = self.db.execute(
            select(StudentSubjectEnrollment).where(
                StudentSubjectEnrollment.student_id == data.student_id,
                StudentSubjectEnrollment.subject_id == data.subject_id,
            )
        ).scalar_one_or_none()
        if existing:
            existing.is_active = True
            existing.section = data.section.strip()
            existing.semester = data.semester
            self.db.commit()
            self.db.refresh(existing)
            return existing
        enr = StudentSubjectEnrollment(
            student_id=data.student_id,
            subject_id=data.subject_id,
            section=data.section.strip(),
            semester=data.semester,
            is_active=True,
        )
        self.db.add(enr)
        self.db.commit()
        self.db.refresh(enr)
        return enr

    def enroll_cohort(self, data: CohortEnrollmentRequest) -> int:
        subject = self.db.get(Subject, data.subject_id)
        if not subject:
            raise HTTPException(status_code=404, detail="Subject not found.")
        students = self.db.execute(
            select(Student).where(
                Student.status == "ACTIVE",
                Student.department == data.department.strip(),
                Student.year == data.year,
                Student.section == data.section.strip(),
            )
        ).scalars().all()
        added = 0
        for s in students:
            existing = self.db.execute(
                select(StudentSubjectEnrollment).where(
                    StudentSubjectEnrollment.student_id == s.id,
                    StudentSubjectEnrollment.subject_id == data.subject_id,
                )
            ).scalar_one_or_none()
            if not existing:
                self.db.add(
                    StudentSubjectEnrollment(
                        student_id=s.id,
                        subject_id=data.subject_id,
                        section=data.section.strip(),
                        semester=data.semester,
                        is_active=True,
                    )
                )
                added += 1
        self.db.commit()
        return added

    # ------------------------------------------------------------------
    # Timetable Entries & Conflict Detection
    # ------------------------------------------------------------------

    def _check_timetable_conflicts(
        self,
        day_of_week: int,
        start_time: time,
        end_time: time,
        faculty_id: Optional[uuid.UUID],
        classroom: str,
        department: str,
        year: int,
        section: str,
        semester: int,
        exclude_entry_id: Optional[uuid.UUID] = None,
    ) -> None:
        if end_time <= start_time:
            raise HTTPException(status_code=400, detail="End time must be after start time.")

        stmt = select(TimetableEntry).where(
            TimetableEntry.is_active.is_(True),
            TimetableEntry.day_of_week == day_of_week,
        )
        if exclude_entry_id:
            stmt = stmt.where(TimetableEntry.id != exclude_entry_id)

        entries = self.db.execute(stmt).scalars().all()
        for e in entries:
            if not _times_overlap(start_time, end_time, e.start_time, e.end_time):
                continue
            if faculty_id is not None and e.faculty_id == faculty_id:
                raise HTTPException(
                    status_code=409,
                    detail=f"Faculty schedule conflict on day {day_of_week} ({e.start_time}-{e.end_time}).",
                )
            if e.classroom.strip().lower() == classroom.strip().lower():
                raise HTTPException(
                    status_code=409,
                    detail=f"Classroom '{classroom}' is already booked ({e.start_time}-{e.end_time}).",
                )
            if (
                e.department.strip().lower() == department.strip().lower()
                and e.year == year
                and e.section.strip().lower() == section.strip().lower()
                and e.semester == semester
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Class {department}-{section} (Year {year}) already has a lecture at {e.start_time}-{e.end_time}.",
                )

    def create_timetable_entry(self, data: TimetableEntryCreate, actor: User) -> TimetableEntryResponse:
        subject = self.db.get(Subject, data.subject_id)
        if not subject:
            raise HTTPException(status_code=404, detail="Subject not found.")
        faculty = self.db.get(Faculty, data.faculty_id) if data.faculty_id else None
        if data.faculty_id and not faculty:
            raise HTTPException(status_code=404, detail="Faculty not found.")

        self._check_timetable_conflicts(
            day_of_week=data.day_of_week,
            start_time=data.start_time,
            end_time=data.end_time,
            faculty_id=data.faculty_id,
            classroom=data.classroom,
            department=data.department,
            year=data.year,
            section=data.section,
            semester=data.semester,
        )

        if data.effective_from and data.effective_until and data.effective_until < data.effective_from:
            raise HTTPException(status_code=400, detail="effective_until cannot be before effective_from.")

        entry = TimetableEntry(
            subject_id=data.subject_id,
            faculty_id=data.faculty_id,
            session_type=data.session_type,
            classroom=data.classroom.strip(),
            camera_id=data.camera_id,
            department=data.department.strip(),
            year=data.year,
            section=data.section.strip(),
            semester=data.semester,
            day_of_week=data.day_of_week,
            lecture_number=data.lecture_number,
            start_time=data.start_time,
            end_time=data.end_time,
            effective_from=data.effective_from,
            effective_until=data.effective_until,
            is_active=True,
        )
        self.db.add(entry)
        self.db.commit()
        self.db.refresh(entry)
        create_audit_log(
            self.db, action="TIMETABLE_CREATE", entity_type="TIMETABLE",
            actor_user_id=actor.id, entity_id=str(entry.id),
            details={"subject": subject.code, "faculty": faculty.faculty_code if faculty else "UNASSIGNED", "day": data.day_of_week},
        )
        return self._to_timetable_response(entry, subject, faculty)

    def list_timetable(
        self,
        department: Optional[str] = None,
        year: Optional[int] = None,
        section: Optional[str] = None,
        faculty_id: Optional[uuid.UUID] = None,
        day_of_week: Optional[int] = None,
    ) -> List[TimetableEntryResponse]:
        stmt = (
            select(TimetableEntry, Subject, Faculty)
            .join(Subject, TimetableEntry.subject_id == Subject.id)
            .outerjoin(Faculty, TimetableEntry.faculty_id == Faculty.id)
            .where(TimetableEntry.is_active.is_(True))
        )
        if department:
            stmt = stmt.where(TimetableEntry.department == department)
        if year is not None:
            stmt = stmt.where(TimetableEntry.year == year)
        if section:
            stmt = stmt.where(TimetableEntry.section == section)
        if faculty_id:
            stmt = stmt.where(TimetableEntry.faculty_id == faculty_id)
        if day_of_week is not None:
            stmt = stmt.where(TimetableEntry.day_of_week == day_of_week)

        rows = self.db.execute(
            stmt.order_by(TimetableEntry.day_of_week, TimetableEntry.start_time)
        ).all()
        return [self._to_timetable_response(e, s, f) for e, s, f in rows]

    def _to_timetable_response(self, e: TimetableEntry, s: Subject, f: Optional[Faculty]) -> TimetableEntryResponse:
        return TimetableEntryResponse(
            id=e.id,
            subject_id=e.subject_id,
            subject_code=s.code,
            subject_name=s.name,
            faculty_id=e.faculty_id,
            faculty_name=f.name if f else "Unassigned",
            faculty_code=f.faculty_code if f else "",
            session_type=e.session_type,
            classroom=e.classroom,
            camera_id=e.camera_id,
            department=e.department,
            year=e.year,
            section=e.section,
            semester=e.semester,
            day_of_week=e.day_of_week,
            lecture_number=e.lecture_number,
            start_time=e.start_time,
            end_time=e.end_time,
            effective_from=e.effective_from,
            effective_until=e.effective_until,
            is_active=e.is_active,
        )

    def materialize_past_sessions(
        self,
        up_to_date: Optional[date] = None,
        department: Optional[str] = None,
        year: Optional[int] = None,
        section: Optional[str] = None,
        subject_id: Optional[uuid.UUID] = None,
        now_dt: Optional[datetime] = None,
    ) -> int:
        """
        Idempotently generate LectureSession records for all past/started recurring
        TimetableEntry occurrences within effective_from..effective_until and semester
        boundaries, skipping configured holidays and preserving existing overrides
        (CANCELLED, RESCHEDULED, SUBSTITUTED) and attendance records.
        """
        settings = get_settings()
        tz = pytz.timezone(settings.app_timezone)
        now_local = now_dt.astimezone(tz) if now_dt else datetime.now(tz)
        today = now_local.date()
        now_t = now_local.time()
        target_end = min(up_to_date, today) if up_to_date else today

        cal = self.get_academic_calendar()
        holidays = set(cal.holidays)

        stmt = select(TimetableEntry).where(TimetableEntry.is_active.is_(True))
        if department:
            stmt = stmt.where(TimetableEntry.department == department)
        if year is not None:
            stmt = stmt.where(TimetableEntry.year == year)
        if section:
            stmt = stmt.where(TimetableEntry.section == section)
        if subject_id:
            stmt = stmt.where(TimetableEntry.subject_id == subject_id)

        entries = self.db.execute(stmt).scalars().all()
        created_count = 0

        for entry in entries:
            start_candidates = [d for d in (entry.effective_from, cal.semester_start) if d is not None]
            if start_candidates:
                start_bound = max(start_candidates)
            else:
                created_dt = entry.created_at.astimezone(tz).date() if entry.created_at else today
                start_bound = created_dt

            end_candidates = [d for d in (entry.effective_until, cal.semester_end, target_end) if d is not None]
            end_bound = min(end_candidates)

            if start_bound > end_bound:
                continue

            offset = (entry.day_of_week - start_bound.weekday()) % 7
            cur = start_bound + timedelta(days=offset)
            while cur <= end_bound:
                if cur in holidays:
                    cur += timedelta(days=7)
                    continue
                if cur == today and entry.start_time > now_t:
                    cur += timedelta(days=7)
                    continue

                existing = self.db.execute(
                    select(LectureSession.id).where(
                        LectureSession.timetable_entry_id == entry.id,
                        LectureSession.original_date == cur,
                    )
                ).scalar_one_or_none()
                if existing is None:
                    self.get_or_create_lecture_session(entry, cur)
                    created_count += 1
                cur += timedelta(days=7)

        if created_count > 0:
            self.db.commit()
        return created_count

    # ------------------------------------------------------------------
    # Lecture Session Materialization & Active Lecture Resolution
    # ------------------------------------------------------------------

    def get_or_create_lecture_session(self, entry: TimetableEntry, lecture_date: date) -> LectureSession:
        existing = self.db.execute(
            select(LectureSession).where(
                LectureSession.timetable_entry_id == entry.id,
                LectureSession.original_date == lecture_date,
            )
        ).scalar_one_or_none()
        if existing:
            return existing

        subject = self.db.get(Subject, entry.subject_id)
        subj_code = subject.code if subject else "SUBJ"
        label = format_session_label(subj_code, entry.department, entry.section, lecture_date, entry.lecture_number)
        ls = LectureSession(
            timetable_entry_id=entry.id,
            subject_id=entry.subject_id,
            original_faculty_id=entry.faculty_id,
            actual_faculty_id=entry.faculty_id,
            classroom=entry.classroom,
            camera_id=entry.camera_id,
            department=entry.department,
            year=entry.year,
            section=entry.section,
            lecture_date=lecture_date,
            original_date=lecture_date,
            lecture_number=entry.lecture_number,
            start_time=entry.start_time,
            end_time=entry.end_time,
            original_start_time=entry.start_time,
            original_end_time=entry.end_time,
            session_label=label,
            status="SCHEDULED",
            session_type=entry.session_type,
        )
        self.db.add(ls)
        self.db.flush()
        return ls

    def resolve_active_lecture(
        self,
        camera_id: Optional[uuid.UUID] = None,
        at_dt: Optional[datetime] = None,
    ) -> Optional[LectureSessionResponse]:
        """
        Identify the currently active lecture from the timetable / lecture_sessions.
        Respects rescheduled dates/times, blocks cancelled lectures, and enforces
        the permitted attendance window (+/- ATTENDANCE_GRACE_MINUTES).
        """
        settings = get_settings()
        tz = pytz.timezone(settings.app_timezone)
        now_local = at_dt.astimezone(tz) if at_dt else datetime.now(tz)
        today = now_local.date()
        now_t = now_local.time()

        # 1. Check materialized LectureSessions scheduled for `today` (includes RESCHEDULED & SUBSTITUTED)
        ls_stmt = select(LectureSession).where(
            LectureSession.lecture_date == today,
            LectureSession.status != "CANCELLED",
        )
        if camera_id:
            ls_stmt = ls_stmt.where(
                or_(LectureSession.camera_id == camera_id, LectureSession.camera_id.is_(None))
            )

        sessions = self.db.execute(ls_stmt).scalars().all()
        for ls in sessions:
            win_start = _add_minutes_to_time(ls.start_time, -ATTENDANCE_GRACE_MINUTES)
            win_end = _add_minutes_to_time(ls.end_time, ATTENDANCE_GRACE_MINUTES)
            if win_start <= now_t <= win_end:
                return self._to_lecture_response(ls)

        # 2. Materialize matching recurring TimetableEntry for `today.weekday()` if not already overridden
        tt_stmt = select(TimetableEntry).where(
            TimetableEntry.is_active.is_(True),
            TimetableEntry.day_of_week == today.weekday(),
        )
        if camera_id:
            tt_stmt = tt_stmt.where(
                or_(TimetableEntry.camera_id == camera_id, TimetableEntry.camera_id.is_(None))
            )
        entries = self.db.execute(tt_stmt).scalars().all()
        for entry in entries:
            if entry.effective_from and today < entry.effective_from:
                continue
            if entry.effective_until and today > entry.effective_until:
                continue
            # Check if this entry already has a LectureSession for `original_date == today`
            # (e.g., if it was CANCELLED or RESCHEDULED away from today, do NOT re-activate!)
            override = self.db.execute(
                select(LectureSession).where(
                    LectureSession.timetable_entry_id == entry.id,
                    LectureSession.original_date == today,
                )
            ).scalar_one_or_none()
            if override is not None:
                continue

            win_start = _add_minutes_to_time(entry.start_time, -ATTENDANCE_GRACE_MINUTES)
            win_end = _add_minutes_to_time(entry.end_time, ATTENDANCE_GRACE_MINUTES)
            if win_start <= now_t <= win_end:
                ls = self.get_or_create_lecture_session(entry, today)
                self.db.commit()
                self.db.refresh(ls)
                return self._to_lecture_response(ls)

        return None

    def _to_lecture_response(self, ls: LectureSession) -> LectureSessionResponse:
        subj = self.db.get(Subject, ls.subject_id)
        orig_fac = self.db.get(Faculty, ls.original_faculty_id) if ls.original_faculty_id else None
        act_fac = self.db.get(Faculty, ls.actual_faculty_id) if ls.actual_faculty_id else None
        return LectureSessionResponse(
            id=ls.id,
            timetable_entry_id=ls.timetable_entry_id,
            subject_id=ls.subject_id,
            subject_code=subj.code if subj else "",
            subject_name=subj.name if subj else "",
            original_faculty_id=ls.original_faculty_id,
            original_faculty_name=orig_fac.name if orig_fac else "Unassigned",
            actual_faculty_id=ls.actual_faculty_id,
            actual_faculty_name=act_fac.name if act_fac else "Unassigned",
            session_type=ls.session_type,
            classroom=ls.classroom,
            camera_id=ls.camera_id,
            department=ls.department,
            year=ls.year,
            section=ls.section,
            lecture_date=ls.lecture_date,
            original_date=ls.original_date,
            lecture_number=ls.lecture_number,
            start_time=ls.start_time,
            end_time=ls.end_time,
            session_label=ls.session_label,
            status=ls.status,
            cancellation_reason=ls.cancellation_reason,
        )

    # ------------------------------------------------------------------
    # Schedule Changes: Swap, Substitution, Cancellation, Rescheduling
    # ------------------------------------------------------------------

    def _notify_users(self, user_ids: List[uuid.UUID], title: str, message: str, request_id: uuid.UUID) -> None:
        for uid in set(user_ids):
            self.db.add(
                ScheduleNotification(
                    user_id=uid,
                    title=title,
                    message=message,
                    related_request_id=request_id,
                )
            )

    def _get_affected_user_ids(self, entry: TimetableEntry, extra_faculty_id: Optional[uuid.UUID] = None) -> List[uuid.UUID]:
        uids: List[uuid.UUID] = []
        fac = self.db.get(Faculty, entry.faculty_id) if entry.faculty_id else None
        if fac and fac.user_id:
            uids.append(fac.user_id)
        if extra_faculty_id:
            fac2 = self.db.get(Faculty, extra_faculty_id)
            if fac2 and fac2.user_id:
                uids.append(fac2.user_id)
        # Notify enrolled students
        stu_rows = self.db.execute(
            select(User.id)
            .join(Student, User.student_id == Student.id)
            .join(StudentSubjectEnrollment, StudentSubjectEnrollment.student_id == Student.id)
            .where(
                StudentSubjectEnrollment.subject_id == entry.subject_id,
                StudentSubjectEnrollment.is_active.is_(True),
                Student.department == entry.department,
                Student.year == entry.year,
                Student.section == entry.section,
            )
        ).scalars().all()
        uids.extend(stu_rows)
        return uids

    def _check_faculty_date_availability(
        self,
        faculty_id: uuid.UUID,
        target_date: date,
        start_t: time,
        end_t: time,
        exclude_tt_id: Optional[uuid.UUID] = None,
    ) -> None:
        # Check LectureSessions on target_date
        ls_rows = self.db.execute(
            select(LectureSession).where(
                LectureSession.lecture_date == target_date,
                LectureSession.actual_faculty_id == faculty_id,
                LectureSession.status != "CANCELLED",
            )
        ).scalars().all()
        for ls in ls_rows:
            if exclude_tt_id and ls.timetable_entry_id == exclude_tt_id:
                continue
            if _times_overlap(start_t, end_t, ls.start_time, ls.end_time):
                raise HTTPException(
                    status_code=409,
                    detail=f"Faculty is already scheduled on {target_date} ({ls.start_time}-{ls.end_time}).",
                )

        # Check recurring TimetableEntries on target_date.weekday() not overridden
        tt_rows = self.db.execute(
            select(TimetableEntry).where(
                TimetableEntry.is_active.is_(True),
                TimetableEntry.day_of_week == target_date.weekday(),
                TimetableEntry.faculty_id == faculty_id,
            )
        ).scalars().all()
        for tt in tt_rows:
            if exclude_tt_id and tt.id == exclude_tt_id:
                continue
            overridden = self.db.execute(
                select(LectureSession).where(
                    LectureSession.timetable_entry_id == tt.id,
                    LectureSession.original_date == target_date,
                )
            ).scalar_one_or_none()
            if overridden is not None:
                continue
            if _times_overlap(start_t, end_t, tt.start_time, tt.end_time):
                raise HTTPException(
                    status_code=409,
                    detail=f"Faculty has a recurring class on {target_date} ({tt.start_time}-{tt.end_time}).",
                )

    def _check_classroom_date_availability(
        self,
        classroom: str,
        target_date: date,
        start_t: time,
        end_t: time,
        exclude_tt_id: Optional[uuid.UUID] = None,
    ) -> None:
        cls_norm = classroom.strip().lower()
        ls_rows = self.db.execute(
            select(LectureSession).where(
                LectureSession.lecture_date == target_date,
                LectureSession.status != "CANCELLED",
            )
        ).scalars().all()
        for ls in ls_rows:
            if exclude_tt_id and ls.timetable_entry_id == exclude_tt_id:
                continue
            if ls.classroom.strip().lower() == cls_norm and _times_overlap(start_t, end_t, ls.start_time, ls.end_time):
                raise HTTPException(
                    status_code=409,
                    detail=f"Classroom '{classroom}' is occupied on {target_date} ({ls.start_time}-{ls.end_time}).",
                )

        tt_rows = self.db.execute(
            select(TimetableEntry).where(
                TimetableEntry.is_active.is_(True),
                TimetableEntry.day_of_week == target_date.weekday(),
            )
        ).scalars().all()
        for tt in tt_rows:
            if exclude_tt_id and tt.id == exclude_tt_id:
                continue
            if tt.classroom.strip().lower() != cls_norm:
                continue
            overridden = self.db.execute(
                select(LectureSession).where(
                    LectureSession.timetable_entry_id == tt.id,
                    LectureSession.original_date == target_date,
                )
            ).scalar_one_or_none()
            if overridden is not None:
                continue
            if _times_overlap(start_t, end_t, tt.start_time, tt.end_time):
                raise HTTPException(
                    status_code=409,
                    detail=f"Classroom '{classroom}' is booked on {target_date} ({tt.start_time}-{tt.end_time}).",
                )

    def create_swap_request(self, data: SwapRequestCreate, actor: User) -> ScheduleChangeRequestResponse:
        e1 = self.db.get(TimetableEntry, data.timetable_entry_id)
        e2 = self.db.get(TimetableEntry, data.target_timetable_entry_id)
        if not e1 or not e2:
            raise HTTPException(status_code=404, detail="Timetable entry not found.")
        if e1.faculty_id is None or e2.faculty_id is None:
            raise HTTPException(status_code=400, detail="Both lectures must have assigned faculty to swap.")
        if e1.faculty_id == e2.faculty_id:
            raise HTTPException(status_code=400, detail="Cannot swap lectures belonging to the same faculty.")

        # Check swapped availability: faculty 1 at slot 2, faculty 2 at slot 1
        self._check_faculty_date_availability(e1.faculty_id, data.lecture_date, e2.start_time, e2.end_time, exclude_tt_id=e2.id)
        self._check_faculty_date_availability(e2.faculty_id, data.lecture_date, e1.start_time, e1.end_time, exclude_tt_id=e1.id)

        ls1 = self.get_or_create_lecture_session(e1, data.lecture_date)
        req = ScheduleChangeRequest(
            request_type="SWAP",
            status="PENDING_PEER",
            lecture_session_id=ls1.id,
            timetable_entry_id=e1.id,
            target_timetable_entry_id=e2.id,
            requested_by_user_id=actor.id,
            original_faculty_id=e1.faculty_id,
            target_faculty_id=e2.faculty_id,
            original_date=data.lecture_date,
            original_start_time=e1.start_time,
            original_end_time=e1.end_time,
            proposed_date=data.lecture_date,
            proposed_start_time=e2.start_time,
            proposed_end_time=e2.end_time,
            proposed_classroom=e2.classroom,
            reason=data.reason,
            peer_approved=False,
        )
        self.db.add(req)
        self.db.commit()
        self.db.refresh(req)
        return self._to_scr_response(req)

    def create_substitution_request(self, data: SubstitutionRequestCreate, actor: User) -> ScheduleChangeRequestResponse:
        entry = self.db.get(TimetableEntry, data.timetable_entry_id)
        target_fac = self.db.get(Faculty, data.target_faculty_id)
        if not entry or not target_fac:
            raise HTTPException(status_code=404, detail="Timetable entry or replacement faculty not found.")
        if entry.faculty_id == target_fac.id:
            raise HTTPException(status_code=400, detail="Replacement faculty must be different from assigned faculty.")

        self._check_faculty_date_availability(target_fac.id, data.lecture_date, entry.start_time, entry.end_time)

        ls = self.get_or_create_lecture_session(entry, data.lecture_date)
        req = ScheduleChangeRequest(
            request_type="SUBSTITUTION",
            status="PENDING_PEER",
            lecture_session_id=ls.id,
            timetable_entry_id=entry.id,
            requested_by_user_id=actor.id,
            original_faculty_id=entry.faculty_id,
            target_faculty_id=target_fac.id,
            original_date=data.lecture_date,
            original_start_time=entry.start_time,
            original_end_time=entry.end_time,
            proposed_date=data.lecture_date,
            proposed_start_time=entry.start_time,
            proposed_end_time=entry.end_time,
            proposed_classroom=entry.classroom,
            reason=data.reason,
            peer_approved=False,
        )
        self.db.add(req)
        self.db.commit()
        self.db.refresh(req)
        return self._to_scr_response(req)

    def create_cancellation_request(self, data: CancellationRequestCreate, actor: User) -> ScheduleChangeRequestResponse:
        entry = self.db.get(TimetableEntry, data.timetable_entry_id)
        if not entry:
            raise HTTPException(status_code=404, detail="Timetable entry not found.")

        ls = self.get_or_create_lecture_session(entry, data.lecture_date)
        is_admin = actor.role == "ADMIN"
        req = ScheduleChangeRequest(
            request_type="CANCELLATION",
            status="APPROVED" if is_admin else "PENDING_ADMIN",
            lecture_session_id=ls.id,
            timetable_entry_id=entry.id,
            requested_by_user_id=actor.id,
            original_faculty_id=entry.faculty_id,
            original_date=data.lecture_date,
            original_start_time=entry.start_time,
            original_end_time=entry.end_time,
            reason=data.reason.strip(),
            admin_approved_by=actor.id if is_admin else None,
            admin_responded_at=datetime.now(timezone.utc) if is_admin else None,
        )
        self.db.add(req)
        self.db.flush()

        if is_admin:
            self._apply_cancellation(req, ls, entry)

        self.db.commit()
        self.db.refresh(req)
        return self._to_scr_response(req)

    def create_reschedule_request(self, data: RescheduleRequestCreate, actor: User) -> ScheduleChangeRequestResponse:
        entry = self.db.get(TimetableEntry, data.timetable_entry_id)
        if not entry:
            raise HTTPException(status_code=404, detail="Timetable entry not found.")
        if data.proposed_end_time <= data.proposed_start_time:
            raise HTTPException(status_code=400, detail="Proposed end time must be after start time.")

        classroom = (data.proposed_classroom or entry.classroom).strip()
        if entry.faculty_id is not None:
            self._check_faculty_date_availability(
                entry.faculty_id, data.proposed_date, data.proposed_start_time, data.proposed_end_time, exclude_tt_id=entry.id
            )
        self._check_classroom_date_availability(
            classroom, data.proposed_date, data.proposed_start_time, data.proposed_end_time, exclude_tt_id=entry.id
        )

        ls = self.get_or_create_lecture_session(entry, data.lecture_date)
        is_admin = actor.role == "ADMIN"
        req = ScheduleChangeRequest(
            request_type="RESCHEDULE",
            status="APPROVED" if is_admin else "PENDING_ADMIN",
            lecture_session_id=ls.id,
            timetable_entry_id=entry.id,
            requested_by_user_id=actor.id,
            original_faculty_id=entry.faculty_id,
            original_date=data.lecture_date,
            original_start_time=entry.start_time,
            original_end_time=entry.end_time,
            proposed_date=data.proposed_date,
            proposed_start_time=data.proposed_start_time,
            proposed_end_time=data.proposed_end_time,
            proposed_classroom=classroom,
            reason=data.reason,
            admin_approved_by=actor.id if is_admin else None,
            admin_responded_at=datetime.now(timezone.utc) if is_admin else None,
        )
        self.db.add(req)
        self.db.flush()

        if is_admin:
            self._apply_reschedule(req, ls, entry)

        self.db.commit()
        self.db.refresh(req)
        return self._to_scr_response(req)

    def peer_respond_request(self, request_id: uuid.UUID, decision: ScheduleChangeDecision, actor: User) -> ScheduleChangeRequestResponse:
        req = self.db.get(ScheduleChangeRequest, request_id)
        if not req:
            raise HTTPException(status_code=404, detail="Schedule change request not found.")
        if req.status != "PENDING_PEER":
            raise HTTPException(status_code=400, detail=f"Request is not awaiting peer confirmation (status={req.status}).")

        if actor.role != "ADMIN":
            fac = self.db.execute(select(Faculty).where(Faculty.user_id == actor.id)).scalar_one_or_none()
            if not fac or fac.id != req.target_faculty_id:
                raise HTTPException(status_code=403, detail="Only the target professor or Admin can confirm this request.")

        req.peer_responded_by = actor.id
        req.peer_responded_at = datetime.now(timezone.utc)
        if not decision.approve:
            req.peer_approved = False
            req.status = "REJECTED"
            req.rejection_reason = decision.reason or "Declined by target faculty."
        else:
            req.peer_approved = True
            req.status = "PENDING_ADMIN"

        self.db.commit()
        self.db.refresh(req)
        return self._to_scr_response(req)

    def admin_decide_request(self, request_id: uuid.UUID, decision: ScheduleChangeDecision, actor: User) -> ScheduleChangeRequestResponse:
        req = self.db.get(ScheduleChangeRequest, request_id)
        if not req:
            raise HTTPException(status_code=404, detail="Schedule change request not found.")
        if req.status not in ("PENDING_ADMIN", "PENDING_PEER"):
            raise HTTPException(status_code=400, detail=f"Request already finalized (status={req.status}).")

        if req.request_type in ("SWAP", "SUBSTITUTION") and decision.approve and not req.peer_approved:
            raise HTTPException(status_code=400, detail="Peer/replacement professor confirmation is required before Admin approval.")

        req.admin_approved_by = actor.id
        req.admin_responded_at = datetime.now(timezone.utc)
        if not decision.approve:
            req.status = "REJECTED"
            req.rejection_reason = decision.reason or "Rejected by administrator."
            self.db.commit()
            self.db.refresh(req)
            return self._to_scr_response(req)

        entry = self.db.get(TimetableEntry, req.timetable_entry_id)
        ls = self.db.get(LectureSession, req.lecture_session_id) if req.lecture_session_id else None
        if not entry or not ls:
            raise HTTPException(status_code=404, detail="Associated lecture session not found.")

        if req.request_type == "CANCELLATION":
            self._apply_cancellation(req, ls, entry)
        elif req.request_type == "RESCHEDULE":
            self._apply_reschedule(req, ls, entry)
        elif req.request_type == "SUBSTITUTION":
            self._apply_substitution(req, ls, entry)
        elif req.request_type == "SWAP":
            self._apply_swap(req, ls, entry)

        req.status = "APPROVED"
        self.db.commit()
        self.db.refresh(req)
        return self._to_scr_response(req)

    def _apply_cancellation(self, req: ScheduleChangeRequest, ls: LectureSession, entry: TimetableEntry) -> None:
        ls.status = "CANCELLED"
        ls.cancellation_reason = req.reason
        subj = self.db.get(Subject, entry.subject_id)
        uids = self._get_affected_user_ids(entry)
        self._notify_users(
            uids,
            f"Lecture Cancelled: {subj.code if subj else ''}",
            f"Lecture on {ls.lecture_date} ({ls.start_time}-{ls.end_time}) has been cancelled. Reason: {req.reason}",
            req.id,
        )

    def _apply_reschedule(self, req: ScheduleChangeRequest, ls: LectureSession, entry: TimetableEntry) -> None:
        assert req.proposed_date and req.proposed_start_time and req.proposed_end_time
        subj = self.db.get(Subject, entry.subject_id)
        ls.lecture_date = req.proposed_date
        ls.start_time = req.proposed_start_time
        ls.end_time = req.proposed_end_time
        if req.proposed_classroom:
            ls.classroom = req.proposed_classroom
        ls.status = "RESCHEDULED"
        ls.session_label = format_session_label(
            subj.code if subj else "SUBJ", entry.department, entry.section, req.proposed_date, entry.lecture_number
        )
        uids = self._get_affected_user_ids(entry)
        self._notify_users(
            uids,
            f"Lecture Rescheduled: {subj.code if subj else ''}",
            f"Moved from {req.original_date} to {ls.lecture_date} ({ls.start_time}-{ls.end_time}) in {ls.classroom}.",
            req.id,
        )

    def _apply_substitution(self, req: ScheduleChangeRequest, ls: LectureSession, entry: TimetableEntry) -> None:
        assert req.target_faculty_id
        ls.actual_faculty_id = req.target_faculty_id
        ls.status = "SUBSTITUTED"
        subj = self.db.get(Subject, entry.subject_id)
        rep = self.db.get(Faculty, req.target_faculty_id)
        uids = self._get_affected_user_ids(entry, extra_faculty_id=req.target_faculty_id)
        self._notify_users(
            uids,
            f"Faculty Substitution: {subj.code if subj else ''}",
            f"{rep.name if rep else 'Substitute faculty'} will conduct Lecture {ls.lecture_number} on {ls.lecture_date}.",
            req.id,
        )

    def _apply_swap(self, req: ScheduleChangeRequest, ls1: LectureSession, e1: TimetableEntry) -> None:
        e2 = self.db.get(TimetableEntry, req.target_timetable_entry_id) if req.target_timetable_entry_id else None
        if not e2 or not req.original_date:
            raise HTTPException(status_code=404, detail="Target swap timetable entry not found.")
        ls2 = self.get_or_create_lecture_session(e2, req.original_date)
        ls1.actual_faculty_id = e2.faculty_id
        ls1.status = "SUBSTITUTED"
        ls2.actual_faculty_id = e1.faculty_id
        ls2.status = "SUBSTITUTED"
        uids = self._get_affected_user_ids(e1, extra_faculty_id=e2.faculty_id) + self._get_affected_user_ids(e2)
        self._notify_users(
            uids,
            "Faculty Lecture Swap Approved",
            f"Faculty assignments swapped for {req.original_date} between Lecture {e1.lecture_number} and Lecture {e2.lecture_number}.",
            req.id,
        )

    def list_schedule_requests(self, actor: User) -> List[ScheduleChangeRequestResponse]:
        stmt = select(ScheduleChangeRequest).order_by(ScheduleChangeRequest.created_at.desc())
        if actor.role == "FACULTY":
            fac = self.db.execute(select(Faculty).where(Faculty.user_id == actor.id)).scalar_one_or_none()
            if not fac:
                return []
            stmt = stmt.where(
                or_(
                    ScheduleChangeRequest.original_faculty_id == fac.id,
                    ScheduleChangeRequest.target_faculty_id == fac.id,
                    ScheduleChangeRequest.requested_by_user_id == actor.id,
                )
            )
        rows = self.db.execute(stmt).scalars().all()
        return [self._to_scr_response(r) for r in rows]

    def _to_scr_response(self, r: ScheduleChangeRequest) -> ScheduleChangeRequestResponse:
        entry = self.db.get(TimetableEntry, r.timetable_entry_id)
        subj = self.db.get(Subject, entry.subject_id) if entry else None
        f1 = self.db.get(Faculty, r.original_faculty_id) if r.original_faculty_id else None
        f2 = self.db.get(Faculty, r.target_faculty_id) if r.target_faculty_id else None
        return ScheduleChangeRequestResponse(
            id=r.id,
            request_type=r.request_type,
            status=r.status,
            lecture_session_id=r.lecture_session_id,
            timetable_entry_id=r.timetable_entry_id,
            target_timetable_entry_id=r.target_timetable_entry_id,
            subject_code=subj.code if subj else None,
            subject_name=subj.name if subj else None,
            original_faculty_id=r.original_faculty_id,
            original_faculty_name=f1.name if f1 else None,
            target_faculty_id=r.target_faculty_id,
            target_faculty_name=f2.name if f2 else None,
            proposed_date=r.proposed_date,
            proposed_start_time=r.proposed_start_time,
            proposed_end_time=r.proposed_end_time,
            proposed_classroom=r.proposed_classroom,
            original_date=r.original_date,
            original_start_time=r.original_start_time,
            original_end_time=r.original_end_time,
            reason=r.reason,
            peer_approved=r.peer_approved,
            peer_responded_at=r.peer_responded_at,
            admin_responded_at=r.admin_responded_at,
            rejection_reason=r.rejection_reason,
            created_at=r.created_at,
        )

    def list_notifications(self, user_id: uuid.UUID) -> List[ScheduleNotification]:
        return list(
            self.db.execute(
                select(ScheduleNotification)
                .where(ScheduleNotification.user_id == user_id)
                .order_by(ScheduleNotification.created_at.desc())
                .limit(50)
            ).scalars().all()
        )

    # ------------------------------------------------------------------
    # Student Subject-Wise Attendance & History
    # ------------------------------------------------------------------

    def get_student_subject_summary(
        self, student: Student, now_dt: Optional[datetime] = None
    ) -> StudentAttendanceSummaryResponse:
        thresh = self.get_attendance_threshold()
        settings = get_settings()
        tz = pytz.timezone(settings.app_timezone)
        now_local = now_dt.astimezone(tz) if now_dt else datetime.now(tz)
        today = now_local.date()
        now_t = now_local.time()

        # Materialize any missing historical LectureSession records for this student's cohort
        self.materialize_past_sessions(
            department=student.department,
            year=student.year,
            section=student.section,
            now_dt=now_dt,
        )

        enrollments = self.db.execute(
            select(StudentSubjectEnrollment, Subject)
            .join(Subject, StudentSubjectEnrollment.subject_id == Subject.id)
            .where(
                StudentSubjectEnrollment.student_id == student.id,
                StudentSubjectEnrollment.is_active.is_(True),
                Subject.is_active.is_(True),
            )
            .order_by(Subject.code)
        ).all()

        cards: List[SubjectAttendanceCard] = []
        total_eligible_all = 0
        total_attended_all = 0

        for enr, subj in enrollments:
            # Eligible lecture sessions for this subject + student cohort up to now (excluding CANCELLED & future)
            sessions = self.db.execute(
                select(LectureSession).where(
                    LectureSession.subject_id == subj.id,
                    LectureSession.department == student.department,
                    LectureSession.year == student.year,
                    LectureSession.section == enr.section,
                    LectureSession.status != "CANCELLED",
                    or_(
                        LectureSession.lecture_date < today,
                        and_(LectureSession.lecture_date == today, LectureSession.start_time <= now_t),
                    ),
                )
            ).scalars().all()

            session_ids = [ls.id for ls in sessions]
            att_map = {}
            if session_ids:
                att_rows = self.db.execute(
                    select(AttendanceRecord).where(
                        AttendanceRecord.student_id == student.id,
                        AttendanceRecord.lecture_session_id.in_(session_ids),
                    )
                ).scalars().all()
                att_map = {a.lecture_session_id: a for a in att_rows}

            # Count ended lectures, plus any in-progress lecture today where attendance is already marked
            eligible_sessions = [
                ls for ls in sessions
                if (ls.lecture_date < today or ls.end_time <= now_t or ls.id in att_map)
            ]
            attended = sum(1 for ls in eligible_sessions if ls.id in att_map)
            late_cnt = sum(1 for ls in eligible_sessions if ls.id in att_map and att_map[ls.id].status == "LATE")
            total_eligible = len(eligible_sessions)
            missed = max(0, total_eligible - attended)
            pct = round((attended / total_eligible) * 100.0, 2) if total_eligible > 0 else 100.0

            if total_eligible == 0 or pct >= thresh.required_percentage + thresh.warning_margin:
                indicator = "GREEN"
            elif pct >= thresh.required_percentage:
                indicator = "AMBER"
            else:
                indicator = "RED"

            classes_needed = 0
            projected_pct = pct
            if total_eligible > 0 and pct < thresh.required_percentage:
                r = thresh.required_percentage / 100.0
                if r < 1.0:
                    classes_needed = max(1, math.ceil((r * total_eligible - attended) / (1.0 - r)))
                    projected_pct = round(((attended + classes_needed) / (total_eligible + classes_needed)) * 100.0, 2)
                else:
                    classes_needed = 0

            # Primary assigned faculty from TimetableEntry
            tt = self.db.execute(
                select(TimetableEntry)
                .where(
                    TimetableEntry.subject_id == subj.id,
                    TimetableEntry.department == student.department,
                    TimetableEntry.year == student.year,
                    TimetableEntry.section == enr.section,
                    TimetableEntry.is_active.is_(True),
                )
                .limit(1)
            ).scalar_one_or_none()
            fac = self.db.get(Faculty, tt.faculty_id) if (tt and tt.faculty_id) else None

            cards.append(
                SubjectAttendanceCard(
                    subject_id=subj.id,
                    subject_code=subj.code,
                    subject_name=subj.name,
                    faculty_name=fac.name if fac else "TBA",
                    total_eligible_lectures=total_eligible,
                    lectures_attended=attended,
                    lectures_missed=missed,
                    late_count=late_cnt,
                    attendance_percentage=pct,
                    status_indicator=indicator,
                    classes_needed_for_threshold=classes_needed,
                    projected_percentage_if_attended=projected_pct,
                )
            )
            total_eligible_all += total_eligible
            total_attended_all += attended

        overall_pct = round((total_attended_all / total_eligible_all) * 100.0, 2) if total_eligible_all > 0 else 100.0
        return StudentAttendanceSummaryResponse(
            required_threshold=thresh.required_percentage,
            warning_margin=thresh.warning_margin,
            overall_percentage=overall_pct,
            total_eligible_lectures=total_eligible_all,
            total_attended=total_attended_all,
            total_missed=max(0, total_eligible_all - total_attended_all),
            subjects=cards,
        )

    def get_student_subject_history(
        self,
        student: Student,
        subject_id: Optional[uuid.UUID] = None,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        now_dt: Optional[datetime] = None,
    ) -> List[SubjectAttendanceHistoryItem]:
        settings = get_settings()
        tz = pytz.timezone(settings.app_timezone)
        now_local = now_dt.astimezone(tz) if now_dt else datetime.now(tz)
        today = now_local.date()
        now_t = now_local.time()

        self.materialize_past_sessions(
            department=student.department,
            year=student.year,
            section=student.section,
            subject_id=subject_id,
            now_dt=now_dt,
        )

        enr_stmt = select(StudentSubjectEnrollment, Subject).join(
            Subject, StudentSubjectEnrollment.subject_id == Subject.id
        ).where(
            StudentSubjectEnrollment.student_id == student.id,
            StudentSubjectEnrollment.is_active.is_(True),
        )
        if subject_id:
            enr_stmt = enr_stmt.where(Subject.id == subject_id)
        enrollments = self.db.execute(enr_stmt).all()

        items: List[SubjectAttendanceHistoryItem] = []
        for enr, subj in enrollments:
            ls_stmt = select(LectureSession).where(
                LectureSession.subject_id == subj.id,
                LectureSession.department == student.department,
                LectureSession.year == student.year,
                LectureSession.section == enr.section,
                LectureSession.status != "CANCELLED",
                or_(
                    LectureSession.lecture_date < today,
                    and_(LectureSession.lecture_date == today, LectureSession.start_time <= now_t),
                ),
            )
            if from_date:
                ls_stmt = ls_stmt.where(LectureSession.lecture_date >= from_date)
            if to_date:
                ls_stmt = ls_stmt.where(LectureSession.lecture_date <= to_date)

            sessions = self.db.execute(ls_stmt).scalars().all()
            if not sessions:
                continue

            att_rows = self.db.execute(
                select(AttendanceRecord).where(
                    AttendanceRecord.student_id == student.id,
                    AttendanceRecord.lecture_session_id.in_([s.id for s in sessions]),
                )
            ).scalars().all()
            att_map = {a.lecture_session_id: a for a in att_rows}

            for ls in sessions:
                att = att_map.get(ls.id)
                orig_fac = self.db.get(Faculty, ls.original_faculty_id) if ls.original_faculty_id else None
                act_fac = self.db.get(Faculty, ls.actual_faculty_id) if ls.actual_faculty_id else None
                if att is not None:
                    hist_status = att.status
                elif ls.lecture_date == today and ls.end_time > now_t:
                    hist_status = "PENDING"
                else:
                    hist_status = "ABSENT"
                items.append(
                    SubjectAttendanceHistoryItem(
                        lecture_session_id=ls.id,
                        lecture_date=ls.lecture_date,
                        subject_id=subj.id,
                        subject_code=subj.code,
                        subject_name=subj.name,
                        start_time=ls.start_time,
                        end_time=ls.end_time,
                        status=hist_status,
                        marked_at=att.marked_at if att else None,
                        conducting_faculty_name=act_fac.name if act_fac else "TBA",
                        original_faculty_name=orig_fac.name if orig_fac else "TBA",
                        was_substituted=(ls.actual_faculty_id != ls.original_faculty_id),
                        classroom=ls.classroom,
                    )
                )

        items.sort(key=lambda x: (x.lecture_date, x.start_time), reverse=True)
        return items

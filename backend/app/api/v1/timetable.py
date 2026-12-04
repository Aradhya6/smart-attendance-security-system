"""
Timetable, Faculty, Subject, Enrollment, Schedule Change & Notification APIs.
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.deps import get_current_user, get_db, require_role
from backend.app.models.student import Student
from backend.app.models.timetable import Faculty, ScheduleNotification
from backend.app.models.user import User
from backend.app.schemas.timetable import (
    AcademicCalendarSettings,
    AttendanceThresholdSettings,
    CancellationRequestCreate,
    CohortEnrollmentRequest,
    EnrollmentCreate,
    FacultyCreate,
    FacultyResponse,
    LectureSessionResponse,
    RescheduleRequestCreate,
    ScheduleChangeDecision,
    ScheduleChangeRequestResponse,
    ScheduleNotificationResponse,
    SubjectCreate,
    SubjectResponse,
    SubstitutionRequestCreate,
    SwapRequestCreate,
    TimetableEntryCreate,
    TimetableEntryResponse,
)
from backend.app.services.timetable_service import TimetableService

router = APIRouter(prefix="/timetable", tags=["timetable"])


# ------------------------------------------------------------------
# Threshold Settings
# ------------------------------------------------------------------

@router.get("/settings/threshold", response_model=AttendanceThresholdSettings)
def get_attendance_threshold(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return TimetableService(db).get_attendance_threshold()


@router.put("/settings/threshold", response_model=AttendanceThresholdSettings)
def update_attendance_threshold(
    payload: AttendanceThresholdSettings,
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).update_attendance_threshold(payload, actor=current_user)


@router.get("/settings/calendar", response_model=AcademicCalendarSettings)
def get_academic_calendar(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return TimetableService(db).get_academic_calendar()


@router.put("/settings/calendar", response_model=AcademicCalendarSettings)
def update_academic_calendar(
    payload: AcademicCalendarSettings,
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).update_academic_calendar(payload, actor=current_user)


@router.post("/sessions/materialize")
def materialize_past_sessions(
    up_to_date: Optional[date] = Query(None),
    department: Optional[str] = Query(None),
    year: Optional[int] = Query(None),
    section: Optional[str] = Query(None),
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    count = TimetableService(db).materialize_past_sessions(
        up_to_date=up_to_date, department=department, year=year, section=section
    )
    return {"materialized_count": count}


@router.post("/import-official-7a")
def import_official_7th_sem_div_a_endpoint(
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    """Idempotently import the official 7th Semester CSE Division-A timetable."""
    from backend.app.services.official_timetable_importer import import_official_7th_sem_div_a
    return import_official_7th_sem_div_a(db)


# ------------------------------------------------------------------
# Faculty & Subjects
# ------------------------------------------------------------------

@router.post("/faculty", response_model=FacultyResponse, status_code=status.HTTP_201_CREATED)
def create_faculty(
    payload: FacultyCreate,
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).create_faculty(payload, actor=current_user)


@router.get("/faculty", response_model=List[FacultyResponse])
def list_faculty(
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "FACULTY")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).list_faculty()


@router.post("/subjects", response_model=SubjectResponse, status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate,
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).create_subject(payload, actor=current_user)


@router.get("/subjects", response_model=List[SubjectResponse])
def list_subjects(
    department: Optional[str] = Query(None),
    year: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return TimetableService(db).list_subjects(department=department, year=year)


@router.post("/enrollments", status_code=status.HTTP_201_CREATED)
def enroll_student(
    payload: EnrollmentCreate,
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    enr = TimetableService(db).enroll_student(payload)
    return {"id": str(enr.id), "student_id": str(enr.student_id), "subject_id": str(enr.subject_id)}


@router.post("/enrollments/cohort", status_code=status.HTTP_201_CREATED)
def enroll_cohort(
    payload: CohortEnrollmentRequest,
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    count = TimetableService(db).enroll_cohort(payload)
    return {"enrolled_count": count}


# ------------------------------------------------------------------
# Timetable Entries & Active Lecture Resolution
# ------------------------------------------------------------------

@router.post("/entries", response_model=TimetableEntryResponse, status_code=status.HTTP_201_CREATED)
def create_timetable_entry(
    payload: TimetableEntryCreate,
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).create_timetable_entry(payload, actor=current_user)


@router.get("/entries", response_model=List[TimetableEntryResponse])
def list_timetable_entries(
    department: Optional[str] = Query(None),
    year: Optional[int] = Query(None),
    section: Optional[str] = Query(None),
    faculty_id: Optional[uuid.UUID] = Query(None),
    day_of_week: Optional[int] = Query(None, ge=0, le=6),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = TimetableService(db)
    if current_user.role == "STUDENT":
        if current_user.student_id is None:
            return []
        stu = db.get(Student, current_user.student_id)
        if not stu:
            return []
        return svc.list_timetable(
            department=stu.department,
            year=stu.year,
            section=stu.section,
            day_of_week=day_of_week,
        )
    if current_user.role == "FACULTY":
        fac = db.execute(select(Faculty).where(Faculty.user_id == current_user.id)).scalar_one_or_none()
        if not fac:
            return []
        return svc.list_timetable(faculty_id=fac.id, day_of_week=day_of_week)

    return svc.list_timetable(
        department=department,
        year=year,
        section=section,
        faculty_id=faculty_id,
        day_of_week=day_of_week,
    )


@router.get("/active-lecture", response_model=Optional[LectureSessionResponse])
def get_active_lecture(
    camera_id: Optional[uuid.UUID] = Query(None),
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "FACULTY")),
    db: Session = Depends(get_db),
):
    """Return the currently active lecture from the timetable, or null if none."""
    return TimetableService(db).resolve_active_lecture(camera_id=camera_id)


# ------------------------------------------------------------------
# Schedule Changes: Swap, Substitution, Cancellation, Reschedule
# ------------------------------------------------------------------

@router.post("/changes/swap", response_model=ScheduleChangeRequestResponse, status_code=status.HTTP_201_CREATED)
def request_swap(
    payload: SwapRequestCreate,
    current_user: User = Depends(require_role("ADMIN", "FACULTY")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).create_swap_request(payload, actor=current_user)


@router.post("/changes/substitution", response_model=ScheduleChangeRequestResponse, status_code=status.HTTP_201_CREATED)
def request_substitution(
    payload: SubstitutionRequestCreate,
    current_user: User = Depends(require_role("ADMIN", "FACULTY")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).create_substitution_request(payload, actor=current_user)


@router.post("/changes/cancel", response_model=ScheduleChangeRequestResponse, status_code=status.HTTP_201_CREATED)
def request_cancellation(
    payload: CancellationRequestCreate,
    current_user: User = Depends(require_role("ADMIN", "FACULTY")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).create_cancellation_request(payload, actor=current_user)


@router.post("/changes/reschedule", response_model=ScheduleChangeRequestResponse, status_code=status.HTTP_201_CREATED)
def request_reschedule(
    payload: RescheduleRequestCreate,
    current_user: User = Depends(require_role("ADMIN", "FACULTY")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).create_reschedule_request(payload, actor=current_user)


@router.post("/changes/{request_id}/peer-respond", response_model=ScheduleChangeRequestResponse)
def peer_respond(
    request_id: uuid.UUID,
    decision: ScheduleChangeDecision,
    current_user: User = Depends(require_role("ADMIN", "FACULTY")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).peer_respond_request(request_id, decision, actor=current_user)


@router.post("/changes/{request_id}/admin-decide", response_model=ScheduleChangeRequestResponse)
def admin_decide(
    request_id: uuid.UUID,
    decision: ScheduleChangeDecision,
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).admin_decide_request(request_id, decision, actor=current_user)


@router.get("/changes", response_model=List[ScheduleChangeRequestResponse])
def list_schedule_changes(
    current_user: User = Depends(require_role("ADMIN", "FACULTY")),
    db: Session = Depends(get_db),
):
    return TimetableService(db).list_schedule_requests(actor=current_user)


# ------------------------------------------------------------------
# Schedule Notifications
# ------------------------------------------------------------------

@router.get("/notifications", response_model=List[ScheduleNotificationResponse])
def list_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return TimetableService(db).list_notifications(current_user.id)


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notif = db.get(ScheduleNotification, notification_id)
    if not notif or notif.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Notification not found.")
    notif.is_read = True
    db.commit()
    return {"ok": True}

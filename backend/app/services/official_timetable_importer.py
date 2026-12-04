"""
Idempotent importer for the Official 7th Semester CSE Division-A Timetable
(K.L.S. Gogte Institute of Technology, Belagavi — Classroom AS-04, Effective 2026-08-27).
"""
from __future__ import annotations

from datetime import date, time
from typing import Dict, List, Optional, Tuple
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.security import hash_password
from backend.app.models.student import Student
from backend.app.models.system_setting import SystemSetting
from backend.app.models.timetable import (
    Faculty,
    StudentSubjectEnrollment,
    Subject,
    TimetableEntry,
)
from backend.app.models.user import User

OFFICIAL_EFFECTIVE_DATE = date(2026, 8, 27)
OFFICIAL_DEPARTMENT = "CSE"
OFFICIAL_YEAR = 4
OFFICIAL_SEMESTER = 7
OFFICIAL_SECTION = "A"
OFFICIAL_CLASSROOM = "AS-04"

FACULTY_DEFS: List[Tuple[str, str, str, Optional[str]]] = [
    ("FAC-RB", "Dr. Ranjana B", "ranjana.b@git.edu", "Professor"),
    ("FAC-UK", "Dr. Umesh K", "umesh.k@git.edu", "Professor"),
    ("FAC-PS", "Prof. Poonam S", "poonam.s@git.edu", "Class Coordinator"),
    ("FAC-AD", "Prof. Amruta D", "amruta.d@git.edu", "Assistant Professor"),
    ("FAC-SK", "Prof. Seena K", "seena.k@git.edu", "Assistant Professor"),
    ("FAC-PNK-PKK", "PNK, PKK", "project.7a@git.edu", "Project Guides"),
    ("FAC-PK", "Dr. Pavan K", "pavan.k@git.edu", "Professor"),
]

# (code, name, credits)
SUBJECT_DEFS: List[Tuple[str, str, int]] = [
    ("22CS71", "Big Data and Analytics", 4),
    ("22CS72", "Unix System and Network Programming", 4),
    ("22CS73", "Distributed and Cloud Computing", 3),
    ("22CS741", "Cryptography and Network Security", 3),
    ("22CS752", "Database Management System (OE)", 3),
    ("22CS76", "Major Project Phase-II", 6),
    ("22AECCS77", "Indian Knowledge System", 1),
    ("OE", "Open Elective", 3),
    ("PE", "Professional Elective", 3),
]

# (day_of_week, lecture_number, start_time, end_time, subject_code, faculty_code_or_none, session_type)
WEEKLY_SLOTS: List[Tuple[int, int, time, time, str, Optional[str], str]] = [
    # Monday (0)
    (0, 1, time(10, 0), time(10, 55), "22CS73", "FAC-PS", "LECTURE"),
    (0, 2, time(10, 55), time(11, 50), "22CS72", "FAC-UK", "LECTURE"),
    (0, 3, time(12, 20), time(13, 15), "OE", None, "ELECTIVE"),
    (0, 4, time(14, 0), time(14, 55), "PE", None, "ELECTIVE"),
    (0, 5, time(15, 0), time(17, 0), "22CS71", "FAC-RB", "LAB"),
    # Tuesday (1)
    (1, 1, time(10, 0), time(10, 55), "22CS73", "FAC-PS", "LECTURE"),
    (1, 2, time(10, 55), time(11, 50), "22CS71", "FAC-RB", "LECTURE"),
    (1, 3, time(12, 20), time(13, 15), "OE", None, "ELECTIVE"),
    (1, 4, time(14, 0), time(14, 55), "22AECCS77", "FAC-PK", "LECTURE"),
    # Wednesday (2)
    (2, 1, time(10, 0), time(10, 55), "22CS71", "FAC-RB", "LECTURE"),
    (2, 2, time(10, 55), time(11, 50), "22CS72", "FAC-UK", "LECTURE"),
    (2, 3, time(12, 20), time(13, 15), "OE", None, "ELECTIVE"),
    (2, 5, time(15, 0), time(17, 0), "22CS72", "FAC-UK", "LAB"),
    # Thursday (3)
    (3, 1, time(10, 0), time(10, 55), "22CS71", "FAC-RB", "LECTURE"),
    (3, 2, time(10, 55), time(11, 50), "22CS73", "FAC-PS", "LECTURE"),
    (3, 3, time(12, 20), time(13, 15), "PE", None, "ELECTIVE"),
    (3, 4, time(14, 0), time(14, 55), "22CS76", "FAC-PNK-PKK", "PROJECT"),
    (3, 5, time(15, 0), time(17, 0), "22CS76", "FAC-PNK-PKK", "PROJECT"),
    # Friday (4)
    (4, 1, time(10, 0), time(10, 55), "22CS72", "FAC-UK", "LECTURE"),
    (4, 2, time(10, 55), time(11, 50), "22CS73", "FAC-PS", "TUTORIAL"),
    (4, 3, time(12, 20), time(13, 15), "PE", None, "ELECTIVE"),
]


def import_official_7th_sem_div_a(db: Session) -> Dict[str, int]:
    """
    Idempotently import subjects, faculty, timetable slots, and Division-A student
    enrollments for 7th Semester CSE Division-A. Safe to run multiple times.
    """
    faculty_created = 0
    faculty_map: Dict[str, Faculty] = {}

    for code, name, email, designation in FACULTY_DEFS:
        fac = db.execute(select(Faculty).where(Faculty.faculty_code == code)).scalar_one_or_none()
        if fac is None:
            existing_user = db.execute(
                select(User).where((User.username == code) | (func.lower(User.email) == email.lower()))
            ).scalar_one_or_none()
            user_id = existing_user.id if existing_user else None
            if existing_user is None:
                u = User(
                    username=code,
                    email=email.lower(),
                    password_hash=hash_password(code),
                    role="FACULTY",
                    is_active=True,
                    must_change_password=True,
                )
                db.add(u)
                db.flush()
                user_id = u.id

            fac = Faculty(
                faculty_code=code,
                name=name,
                email=email.lower(),
                department=OFFICIAL_DEPARTMENT,
                designation=designation,
                user_id=user_id,
                is_active=True,
            )
            db.add(fac)
            db.flush()
            faculty_created += 1
        faculty_map[code] = fac

    subjects_created = 0
    subject_map: Dict[str, Subject] = {}
    for code, name, credits in SUBJECT_DEFS:
        subj = db.execute(select(Subject).where(Subject.code == code)).scalar_one_or_none()
        if subj is None:
            subj = Subject(
                code=code,
                name=name,
                department=OFFICIAL_DEPARTMENT,
                year=OFFICIAL_YEAR,
                semester=OFFICIAL_SEMESTER,
                credits=credits,
                is_active=True,
            )
            db.add(subj)
            db.flush()
            subjects_created += 1
        subject_map[code] = subj

    entries_created = 0
    for day, lec_num, start_t, end_t, subj_code, fac_code, sess_type in WEEKLY_SLOTS:
        subj = subject_map[subj_code]
        fac = faculty_map[fac_code] if fac_code else None
        existing = db.execute(
            select(TimetableEntry).where(
                TimetableEntry.department == OFFICIAL_DEPARTMENT,
                TimetableEntry.year == OFFICIAL_YEAR,
                TimetableEntry.section == OFFICIAL_SECTION,
                TimetableEntry.semester == OFFICIAL_SEMESTER,
                TimetableEntry.day_of_week == day,
                TimetableEntry.start_time == start_t,
                TimetableEntry.end_time == end_t,
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                TimetableEntry(
                    subject_id=subj.id,
                    faculty_id=fac.id if fac else None,
                    session_type=sess_type,
                    classroom=OFFICIAL_CLASSROOM,
                    department=OFFICIAL_DEPARTMENT,
                    year=OFFICIAL_YEAR,
                    section=OFFICIAL_SECTION,
                    semester=OFFICIAL_SEMESTER,
                    day_of_week=day,
                    lecture_number=lec_num,
                    start_time=start_t,
                    end_time=end_t,
                    effective_from=OFFICIAL_EFFECTIVE_DATE,
                    is_active=True,
                )
            )
            entries_created += 1

    # Enroll active CSE Year 4 Section A students into the scheduled 7th-semester subjects
    enrollments_created = 0
    div_a_students = db.execute(
        select(Student).where(
            Student.status == "ACTIVE",
            func.upper(Student.department) == OFFICIAL_DEPARTMENT,
            Student.year == OFFICIAL_YEAR,
            func.upper(Student.section) == OFFICIAL_SECTION,
        )
    ).scalars().all()
    scheduled_subj_codes = {slot[4] for slot in WEEKLY_SLOTS}
    for stu in div_a_students:
        for scode in scheduled_subj_codes:
            subj = subject_map[scode]
            ex = db.execute(
                select(StudentSubjectEnrollment).where(
                    StudentSubjectEnrollment.student_id == stu.id,
                    StudentSubjectEnrollment.subject_id == subj.id,
                )
            ).scalar_one_or_none()
            if ex is None:
                db.add(
                    StudentSubjectEnrollment(
                        student_id=stu.id,
                        subject_id=subj.id,
                        section=OFFICIAL_SECTION,
                        semester=OFFICIAL_SEMESTER,
                        is_active=True,
                    )
                )
                enrollments_created += 1

    # Configure academic_calendar semester_start if not set
    cal = db.get(SystemSetting, "academic_calendar")
    if cal is None:
        db.add(
            SystemSetting(
                key="academic_calendar",
                value={"semester_start": OFFICIAL_EFFECTIVE_DATE.isoformat(), "semester_end": None, "holidays": []},
            )
        )

    db.commit()
    return {
        "faculty_created": faculty_created,
        "subjects_created": subjects_created,
        "entries_created": entries_created,
        "enrollments_created": enrollments_created,
    }

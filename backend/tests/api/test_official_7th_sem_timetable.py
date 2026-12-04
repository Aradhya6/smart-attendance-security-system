"""
Verification tests for the Official 7th Semester CSE Division-A Timetable
(K.L.S. Gogte Institute of Technology, Belagavi — Classroom AS-04, Effective 2026-08-27).
"""
from __future__ import annotations

import uuid
from datetime import date, time

from sqlalchemy import select

from backend.app.core.security import create_access_token
from backend.app.models.attendance import AttendanceRecord
from backend.app.models.camera import Camera
from backend.app.models.timetable import LectureSession
from backend.app.models.user import User
from backend.app.services.official_timetable_importer import (
    OFFICIAL_CLASSROOM,
    OFFICIAL_EFFECTIVE_DATE,
    import_official_7th_sem_div_a,
)
from backend.app.services.timetable_service import TimetableService


def _auth_header(user: User) -> dict[str, str]:
    tok, _, _ = create_access_token({"sub": str(user.id), "username": user.username, "role": user.role})
    return {"Authorization": f"Bearer {tok}"}


def test_official_7th_sem_div_a_import_idempotent_and_attendance(client, admin_token, db_session):
    # Create an active Division-A 7th Sem (Year 4) student
    stu_res = client.post(
        "/api/v1/students",
        json={
            "name": "Div-A Student",
            "email": f"diva_{uuid.uuid4().hex[:6]}@git.edu",
            "department": "CSE",
            "year": 4,
            "consent": True,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert stu_res.status_code == 201
    stu_id = uuid.UUID(stu_res.json()["id"])
    stu_user = db_session.execute(select(User).where(User.student_id == stu_id)).scalar_one()

    # 1. Import via Admin API
    imp1 = client.post(
        "/api/v1/timetable/import-official-7a",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert imp1.status_code == 200, imp1.text
    d1 = imp1.json()
    assert d1["faculty_created"] == 7
    assert d1["subjects_created"] == 9
    assert d1["entries_created"] == 21
    assert d1["enrollments_created"] >= 6

    # 2. Re-importing must be 100% idempotent (0 duplicates)
    imp2 = client.post(
        "/api/v1/timetable/import-official-7a",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert imp2.status_code == 200
    d2 = imp2.json()
    assert d2 == {
        "faculty_created": 0,
        "subjects_created": 0,
        "entries_created": 0,
        "enrollments_created": 0,
    }

    # 3. Admin can view all 21 imported entries in AS-04 effective 2026-08-27
    adm_tt = client.get(
        "/api/v1/timetable/entries?department=CSE&year=4&section=A",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert adm_tt.status_code == 200
    entries = adm_tt.json()
    assert len(entries) == 21
    assert all(e["classroom"] == OFFICIAL_CLASSROOM for e in entries)
    assert all(e["effective_from"] == OFFICIAL_EFFECTIVE_DATE.isoformat() for e in entries)

    # Verify breaks (11:50-12:20, 13:15-14:00) are NOT scheduled as lectures
    for e in entries:
        assert not (e["start_time"] == "11:50:00" and e["end_time"] == "12:20:00")
        assert not (e["start_time"] == "13:15:00" and e["end_time"] == "14:00:00")

    # Verify session types & faculty assignments (no invented faculty on OE/PE)
    oe_entries = [e for e in entries if e["subject_code"] == "OE"]
    pe_entries = [e for e in entries if e["subject_code"] == "PE"]
    assert len(oe_entries) == 3 and all(e["faculty_id"] is None and e["session_type"] == "ELECTIVE" for e in oe_entries)
    assert len(pe_entries) == 3 and all(e["faculty_id"] is None and e["session_type"] == "ELECTIVE" for e in pe_entries)

    labs = [e for e in entries if e["session_type"] == "LAB"]
    assert len(labs) == 2
    tutorials = [e for e in entries if e["session_type"] == "TUTORIAL"]
    assert len(tutorials) == 1 and tutorials[0]["subject_code"] == "22CS73" and tutorials[0]["faculty_name"] == "Prof. Poonam S"
    projects = [e for e in entries if e["session_type"] == "PROJECT"]
    assert len(projects) == 2 and all(e["subject_code"] == "22CS76" and e["faculty_name"] == "PNK, PKK" for e in projects)

    # 4. Division-A student can view the same weekly timetable
    stu_tt = client.get("/api/v1/timetable/entries", headers=_auth_header(stu_user))
    assert stu_tt.status_code == 200
    assert len(stu_tt.json()) == 21

    # 5. Materialize historical lecture sessions & verify subject-wise attendance
    mat = TimetableService(db_session).materialize_past_sessions(
        up_to_date=date(2026, 9, 4),  # Aug 27 (Thu) .. Sep 4 (Fri)
        department="CSE",
        year=4,
        section="A",
    )
    assert mat > 0

    # Mark 1 session PRESENT for student
    cam = Camera(
        id=uuid.uuid4(),
        name=f"AS04Cam-{uuid.uuid4().hex[:5]}",
        location="AS-04",
        source_type="WEBCAM",
        source_url="0",
        enabled=True,
        status="ONLINE",
    )
    db_session.add(cam)
    db_session.flush()

    first_ls = db_session.execute(
        select(LectureSession).where(
            LectureSession.department == "CSE",
            LectureSession.year == 4,
            LectureSession.section == "A",
        ).order_by(LectureSession.lecture_date, LectureSession.start_time)
    ).scalars().first()
    assert first_ls is not None

    db_session.add(
        AttendanceRecord(
            student_id=stu_id,
            camera_id=cam.id,
            attendance_date=first_ls.lecture_date,
            session_label=first_ls.session_label,
            timetable_entry_id=first_ls.timetable_entry_id,
            lecture_session_id=first_ls.id,
            subject_id=first_ls.subject_id,
            conducted_by_faculty_id=first_ls.actual_faculty_id,
            status="PRESENT",
            similarity=0.94,
            method="AUTO",
        )
    )
    db_session.commit()

    sum_res = client.get("/api/v1/attendance/me/summary", headers=_auth_header(stu_user))
    assert sum_res.status_code == 200
    sdata = sum_res.json()
    assert sdata["total_attended"] == 1
    assert sdata["total_eligible_lectures"] >= 1
    assert len(sdata["subjects"]) == 7  # 22CS71, 22CS72, 22CS73, 22CS76, 22AECCS77, OE, PE

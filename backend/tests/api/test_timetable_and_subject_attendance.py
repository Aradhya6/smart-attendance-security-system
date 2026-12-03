"""
Comprehensive tests for Timetable Management, Faculty Scheduling (Swap, Substitution,
Cancellation, Rescheduling), Active Lecture Attendance Linking, and Subject-Wise Student Attendance.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytz
from sqlalchemy import select

from backend.app.core.security import create_access_token, hash_password
from backend.app.models.attendance import AttendanceRecord
from backend.app.models.camera import Camera
from backend.app.models.student import Student
from backend.app.models.timetable import LectureSession, ScheduleNotification
from backend.app.models.user import User
from backend.app.services.timetable_service import TimetableService


def _auth_header(user: User) -> dict[str, str]:
    tok, _, _ = create_access_token({"sub": str(user.id), "username": user.username, "role": user.role})
    return {"Authorization": f"Bearer {tok}"}


def _seed_faculty_pair(client, admin_token, db_session):
    f1_res = client.post(
        "/api/v1/timetable/faculty",
        json={
            "faculty_code": f"FAC1_{uuid.uuid4().hex[:4].upper()}",
            "name": "Dr. Rao",
            "email": f"rao_{uuid.uuid4().hex[:5]}@campus.edu",
            "department": "CSE",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert f1_res.status_code == 201, f1_res.text
    f2_res = client.post(
        "/api/v1/timetable/faculty",
        json={
            "faculty_code": f"FAC2_{uuid.uuid4().hex[:4].upper()}",
            "name": "Prof. Iyer",
            "email": f"iyer_{uuid.uuid4().hex[:5]}@campus.edu",
            "department": "CSE",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert f2_res.status_code == 201, f2_res.text
    f1 = f1_res.json()
    f2 = f2_res.json()
    u1 = db_session.get(User, uuid.UUID(f1["user_id"]))
    u2 = db_session.get(User, uuid.UUID(f2["user_id"]))
    return f1, f2, u1, u2


def test_timetable_overlap_detection(client, admin_token, db_session):
    f1, f2, _, _ = _seed_faculty_pair(client, admin_token, db_session)
    s1 = client.post(
        "/api/v1/timetable/subjects",
        json={"code": f"DBMS_{uuid.uuid4().hex[:4]}", "name": "DBMS", "department": "CSE", "year": 3, "semester": 5},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    s2 = client.post(
        "/api/v1/timetable/subjects",
        json={"code": f"OS_{uuid.uuid4().hex[:4]}", "name": "Operating Systems", "department": "CSE", "year": 3, "semester": 5},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    # Valid entry
    r_ok = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": s1["id"],
            "faculty_id": f1["id"],
            "classroom": "LH-101",
            "department": "CSE",
            "year": 3,
            "section": "A",
            "semester": 5,
            "day_of_week": 0,
            "lecture_number": 1,
            "start_time": "09:00:00",
            "end_time": "10:00:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_ok.status_code == 201

    # Faculty overlap -> 409
    r_fac_conflict = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": s2["id"],
            "faculty_id": f1["id"],
            "classroom": "LH-102",
            "department": "CSE",
            "year": 2,
            "section": "B",
            "semester": 3,
            "day_of_week": 0,
            "lecture_number": 2,
            "start_time": "09:30:00",
            "end_time": "10:30:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_fac_conflict.status_code == 409

    # Classroom overlap -> 409
    r_room_conflict = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": s2["id"],
            "faculty_id": f2["id"],
            "classroom": "LH-101",
            "department": "ECE",
            "year": 2,
            "section": "A",
            "semester": 3,
            "day_of_week": 0,
            "lecture_number": 1,
            "start_time": "09:15:00",
            "end_time": "10:15:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_room_conflict.status_code == 409

    # Cohort overlap -> 409
    r_cohort_conflict = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": s2["id"],
            "faculty_id": f2["id"],
            "classroom": "LH-202",
            "department": "CSE",
            "year": 3,
            "section": "A",
            "semester": 5,
            "day_of_week": 0,
            "lecture_number": 2,
            "start_time": "09:30:00",
            "end_time": "10:30:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_cohort_conflict.status_code == 409


def test_active_lecture_resolution_cancel_reschedule_and_attendance_guard(client, admin_token, db_session):
    f1, _, _, _ = _seed_faculty_pair(client, admin_token, db_session)
    cam = Camera(
        id=uuid.uuid4(),
        name=f"RoomCam-{uuid.uuid4().hex[:5]}",
        location="LH-101",
        source_type="WEBCAM",
        source_url="0",
        enabled=True,
        status="ONLINE",
    )
    db_session.add(cam)
    db_session.flush()

    subj = client.post(
        "/api/v1/timetable/subjects",
        json={"code": "DBMS", "name": "Database Management Systems", "department": "CSE", "year": 3, "semester": 5},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    # Schedule lecture for Monday 10:00-11:00
    tt_res = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": subj["id"],
            "faculty_id": f1["id"],
            "classroom": "LH-101",
            "camera_id": str(cam.id),
            "department": "CSE",
            "year": 3,
            "section": "A",
            "semester": 5,
            "day_of_week": 0,  # Monday
            "lecture_number": 2,
            "start_time": "10:00:00",
            "end_time": "11:00:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert tt_res.status_code == 201
    tt_id = tt_res.json()["id"]

    svc = TimetableService(db_session)
    tz = pytz.timezone("Asia/Kolkata")
    monday_date = date(2026, 12, 7)  # Monday
    during_dt = tz.localize(datetime.combine(monday_date, time(10, 15)))
    outside_dt = tz.localize(datetime.combine(monday_date, time(13, 0)))

    # Active lecture resolved inside window
    active = svc.resolve_active_lecture(camera_id=cam.id, at_dt=during_dt)
    assert active is not None
    assert active.session_label == "DBMS | CSE-A | 07-12-2026 | Lecture 2"

    # Outside window -> None
    assert svc.resolve_active_lecture(camera_id=cam.id, at_dt=outside_dt) is None

    # Reschedule to Tuesday 14:00-15:00
    tuesday_date = date(2026, 12, 8)
    resc_res = client.post(
        "/api/v1/timetable/changes/reschedule",
        json={
            "timetable_entry_id": tt_id,
            "lecture_date": monday_date.isoformat(),
            "proposed_date": tuesday_date.isoformat(),
            "proposed_start_time": "14:00:00",
            "proposed_end_time": "15:00:00",
            "reason": "Lab maintenance",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resc_res.status_code == 201
    assert resc_res.json()["status"] == "APPROVED"

    # Old Monday slot is no longer active; new Tuesday slot is active
    assert svc.resolve_active_lecture(camera_id=cam.id, at_dt=during_dt) is None
    tue_dt = tz.localize(datetime.combine(tuesday_date, time(14, 15)))
    active_tue = svc.resolve_active_lecture(camera_id=cam.id, at_dt=tue_dt)
    assert active_tue is not None
    assert active_tue.status == "RESCHEDULED"
    assert active_tue.session_label == "DBMS | CSE-A | 08-12-2026 | Lecture 2"

    # Cancel lecture -> blocks active resolution
    cancel_res = client.post(
        "/api/v1/timetable/changes/cancel",
        json={
            "timetable_entry_id": tt_id,
            "lecture_date": monday_date.isoformat(),
            "reason": "Faculty medical leave",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert cancel_res.status_code == 201
    assert svc.resolve_active_lecture(camera_id=cam.id, at_dt=tue_dt) is None


def test_substitution_and_swap_approval_workflow(client, admin_token, db_session):
    f1, f2, u1, u2 = _seed_faculty_pair(client, admin_token, db_session)
    s1 = client.post(
        "/api/v1/timetable/subjects",
        json={"code": f"AI_{uuid.uuid4().hex[:4]}", "name": "Artificial Intelligence", "department": "CSE", "year": 3, "semester": 5},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    s2 = client.post(
        "/api/v1/timetable/subjects",
        json={"code": f"ML_{uuid.uuid4().hex[:4]}", "name": "Machine Learning", "department": "CSE", "year": 3, "semester": 5},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    e1 = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": s1["id"],
            "faculty_id": f1["id"],
            "classroom": "LH-301",
            "department": "CSE",
            "year": 3,
            "section": "A",
            "semester": 5,
            "day_of_week": 2,
            "lecture_number": 1,
            "start_time": "09:00:00",
            "end_time": "10:00:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    e2 = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": s2["id"],
            "faculty_id": f2["id"],
            "classroom": "LH-301",
            "department": "CSE",
            "year": 3,
            "section": "A",
            "semester": 5,
            "day_of_week": 2,
            "lecture_number": 2,
            "start_time": "11:00:00",
            "end_time": "12:00:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    lec_date = "2026-12-09"
    # Faculty 1 proposes substitution to Faculty 2
    sub_req = client.post(
        "/api/v1/timetable/changes/substitution",
        json={
            "timetable_entry_id": e1["id"],
            "lecture_date": lec_date,
            "target_faculty_id": f2["id"],
            "reason": "Conference travel",
        },
        headers=_auth_header(u1),
    )
    assert sub_req.status_code == 201
    req_id = sub_req.json()["id"]
    assert sub_req.json()["status"] == "PENDING_PEER"

    # Admin cannot approve before replacement faculty accepts
    premature = client.post(
        f"/api/v1/timetable/changes/{req_id}/admin-decide",
        json={"approve": True},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert premature.status_code == 400

    # Replacement faculty accepts -> PENDING_ADMIN
    peer_ok = client.post(
        f"/api/v1/timetable/changes/{req_id}/peer-respond",
        json={"approve": True},
        headers=_auth_header(u2),
    )
    assert peer_ok.status_code == 200
    assert peer_ok.json()["status"] == "PENDING_ADMIN"

    # Admin approves -> LectureSession updated with actual_faculty_id=f2, original preserved
    adm_ok = client.post(
        f"/api/v1/timetable/changes/{req_id}/admin-decide",
        json={"approve": True},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert adm_ok.status_code == 200
    assert adm_ok.json()["status"] == "APPROVED"

    ls = db_session.get(LectureSession, uuid.UUID(adm_ok.json()["lecture_session_id"]))
    assert ls.original_faculty_id == uuid.UUID(f1["id"])
    assert ls.actual_faculty_id == uuid.UUID(f2["id"])
    assert ls.status == "SUBSTITUTED"

    # Swap rejection test
    swap_req = client.post(
        "/api/v1/timetable/changes/swap",
        json={
            "timetable_entry_id": e1["id"],
            "target_timetable_entry_id": e2["id"],
            "lecture_date": "2026-12-16",
            "reason": "Swap request",
        },
        headers=_auth_header(u1),
    )
    assert swap_req.status_code == 201
    swap_id = swap_req.json()["id"]
    decl = client.post(
        f"/api/v1/timetable/changes/{swap_id}/peer-respond",
        json={"approve": False, "reason": "Busy"},
        headers=_auth_header(u2),
    )
    assert decl.status_code == 200
    assert decl.json()["status"] == "REJECTED"


def test_student_subject_wise_attendance_summary_history_and_isolation(client, admin_token, db_session):
    f1, f2, _, _ = _seed_faculty_pair(client, admin_token, db_session)
    cam = Camera(
        id=uuid.uuid4(),
        name=f"AttCam-{uuid.uuid4().hex[:5]}",
        location="LH-105",
        source_type="WEBCAM",
        source_url="0",
        enabled=True,
        status="ONLINE",
    )
    db_session.add(cam)
    db_session.flush()

    # Configure threshold = 75%, warning_margin = 5%
    t_res = client.put(
        "/api/v1/timetable/settings/threshold",
        json={"required_percentage": 75.0, "warning_margin": 5.0},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert t_res.status_code == 200

    # Create two students in CSE Year 3 Section A
    s1_res = client.post(
        "/api/v1/students",
        json={"name": "Ananya", "email": f"ananya_{uuid.uuid4().hex[:5]}@campus.edu", "department": "CSE", "year": 3, "consent": True},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    s2_res = client.post(
        "/api/v1/students",
        json={"name": "Vikram", "email": f"vikram_{uuid.uuid4().hex[:5]}@campus.edu", "department": "CSE", "year": 3, "consent": True},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    stu1_user = db_session.execute(select(User).where(User.student_id == uuid.UUID(s1_res["id"]))).scalar_one()
    stu2_user = db_session.execute(select(User).where(User.student_id == uuid.UUID(s2_res["id"]))).scalar_one()

    subj_a = client.post(
        "/api/v1/timetable/subjects",
        json={"code": f"CN_{uuid.uuid4().hex[:4]}", "name": "Computer Networks", "department": "CSE", "year": 3, "semester": 5},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    subj_b = client.post(
        "/api/v1/timetable/subjects",
        json={"code": f"SE_{uuid.uuid4().hex[:4]}", "name": "Software Eng", "department": "CSE", "year": 3, "semester": 5},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    # Enroll cohort in both subjects
    for sid in (subj_a["id"], subj_b["id"]):
        enr = client.post(
            "/api/v1/timetable/enrollments/cohort",
            json={"subject_id": sid, "department": "CSE", "year": 3, "section": "A", "semester": 5},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert enr.status_code == 201
        assert enr.json()["enrolled_count"] >= 2

    tt_a = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": subj_a["id"], "faculty_id": f1["id"], "classroom": "LH-105",
            "department": "CSE", "year": 3, "section": "A", "semester": 5,
            "day_of_week": 0, "lecture_number": 1, "start_time": "09:00:00", "end_time": "10:00:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    tt_b = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": subj_b["id"], "faculty_id": f2["id"], "classroom": "LH-106",
            "department": "CSE", "year": 3, "section": "A", "semester": 5,
            "day_of_week": 1, "lecture_number": 2, "start_time": "10:00:00", "end_time": "11:00:00",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    svc = TimetableService(db_session)
    from backend.app.models.timetable import TimetableEntry
    entry_a = db_session.get(TimetableEntry, uuid.UUID(tt_a["id"]))
    entry_b = db_session.get(TimetableEntry, uuid.UUID(tt_b["id"]))

    # Subject A: 4 past lectures (1 substituted, 1 cancelled -> 3 eligible; student 1 attends 3 -> 100% GREEN)
    ls_a1 = svc.get_or_create_lecture_session(entry_a, date.today() - timedelta(days=21))
    ls_a2 = svc.get_or_create_lecture_session(entry_a, date.today() - timedelta(days=14))
    ls_a2.actual_faculty_id = uuid.UUID(f2["id"])
    ls_a2.status = "SUBSTITUTED"
    ls_a3 = svc.get_or_create_lecture_session(entry_a, date.today() - timedelta(days=7))
    ls_a_cancel = svc.get_or_create_lecture_session(entry_a, date.today() - timedelta(days=1))
    ls_a_cancel.status = "CANCELLED"
    # Future lecture must NOT count
    svc.get_or_create_lecture_session(entry_a, date.today() + timedelta(days=7))

    # Subject B: 4 past lectures, student 1 attends 2 -> 50% RED (needs 4 consecutive to reach >=75%)
    ls_b_list = [
        svc.get_or_create_lecture_session(entry_b, date.today() - timedelta(days=20 - i * 4))
        for i in range(4)
    ]

    for idx, ls in enumerate([ls_a1, ls_a2, ls_a3]):
        db_session.add(
            AttendanceRecord(
                student_id=uuid.UUID(s1_res["id"]),
                camera_id=cam.id,
                attendance_date=ls.lecture_date,
                session_label=ls.session_label,
                timetable_entry_id=ls.timetable_entry_id,
                lecture_session_id=ls.id,
                subject_id=ls.subject_id,
                conducted_by_faculty_id=ls.actual_faculty_id,
                status="LATE" if idx == 1 else "PRESENT",
                similarity=0.91,
                method="AUTO",
            )
        )
    for ls in ls_b_list[:2]:
        db_session.add(
            AttendanceRecord(
                student_id=uuid.UUID(s1_res["id"]),
                camera_id=cam.id,
                attendance_date=ls.lecture_date,
                session_label=ls.session_label,
                timetable_entry_id=ls.timetable_entry_id,
                lecture_session_id=ls.id,
                subject_id=ls.subject_id,
                conducted_by_faculty_id=ls.actual_faculty_id,
                status="PRESENT",
                similarity=0.93,
                method="AUTO",
            )
        )
    db_session.commit()

    # Student 1 summary
    sum_res = client.get("/api/v1/attendance/me/summary", headers=_auth_header(stu1_user))
    assert sum_res.status_code == 200, sum_res.text
    sdata = sum_res.json()
    assert sdata["total_eligible_lectures"] == 7  # 3 + 4 (cancelled & future excluded)
    assert sdata["total_attended"] == 5
    assert sdata["total_missed"] == 2
    assert sdata["overall_percentage"] == round((5 / 7) * 100.0, 2)

    by_code = {c["subject_code"]: c for c in sdata["subjects"]}
    card_a = by_code[subj_a["code"]]
    assert card_a["total_eligible_lectures"] == 3
    assert card_a["lectures_attended"] == 3
    assert card_a["status_indicator"] == "GREEN"

    card_b = by_code[subj_b["code"]]
    assert card_b["total_eligible_lectures"] == 4
    assert card_b["lectures_attended"] == 2
    assert card_b["lectures_missed"] == 2
    assert card_b["status_indicator"] == "RED"
    assert card_b["classes_needed_for_threshold"] == 4  # (2+4)/(4+4) = 75%

    # Student 1 history for Subject A shows substituted faculty
    hist_a = client.get(f"/api/v1/attendance/me/history?subject_id={subj_a['id']}", headers=_auth_header(stu1_user)).json()
    assert len(hist_a) == 3
    sub_items = [h for h in hist_a if h["was_substituted"]]
    assert len(sub_items) == 1
    assert sub_items[0]["conducting_faculty_name"] == "Prof. Iyer"
    assert sub_items[0]["original_faculty_name"] == "Dr. Rao"
    assert sub_items[0]["status"] == "LATE"

    # Student 1 history for Subject B includes ABSENT rows
    hist_b = client.get(f"/api/v1/attendance/me/history?subject_id={subj_b['id']}", headers=_auth_header(stu1_user)).json()
    assert len(hist_b) == 4
    assert sum(1 for h in hist_b if h["status"] == "ABSENT") == 2

    # Student 2 isolation: attended 0 of 7
    sum2 = client.get("/api/v1/attendance/me/summary", headers=_auth_header(stu2_user)).json()
    assert sum2["total_attended"] == 0
    assert sum2["total_eligible_lectures"] == 7


def test_historical_lecture_materialization_idempotent_and_boundaries(client, admin_token, db_session):
    """
    Recurring TimetableEntry slots from previous weeks are materialized idempotently,
    respecting effective_from/effective_until, semester boundaries, holidays,
    cancellations, reschedules, substitutions, and existing attendance records.
    """
    f1, f2, _, _ = _seed_faculty_pair(client, admin_token, db_session)
    cam = Camera(
        id=uuid.uuid4(),
        name=f"HistCam-{uuid.uuid4().hex[:5]}",
        location="LH-201",
        source_type="WEBCAM",
        source_url="0",
        enabled=True,
        status="ONLINE",
    )
    db_session.add(cam)
    db_session.flush()

    stu_res = client.post(
        "/api/v1/students",
        json={"name": "Rohan", "email": f"rohan_{uuid.uuid4().hex[:5]}@campus.edu", "department": "ECE", "year": 2, "consent": True},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    stu_user = db_session.execute(select(User).where(User.student_id == uuid.UUID(stu_res["id"]))).scalar_one()

    subj = client.post(
        "/api/v1/timetable/subjects",
        json={"code": f"DSP_{uuid.uuid4().hex[:4]}", "name": "Digital Signal Processing", "department": "ECE", "year": 2, "semester": 4},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    enr = client.post(
        "/api/v1/timetable/enrollments/cohort",
        json={"subject_id": subj["id"], "department": "ECE", "year": 2, "section": "A", "semester": 4},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert enr.status_code == 201

    # Pick a fixed Monday anchor 4 weeks ago relative to today
    today = date.today()
    last_monday = today - timedelta(days=today.weekday() + 7)
    mon_4w_ago = last_monday - timedelta(days=21)  # 4 Mondays: -21, -14, -7, 0 (all strictly < today)
    mon_holiday = mon_4w_ago + timedelta(days=7)    # 2nd Monday is a holiday
    mon_cancelled = mon_4w_ago + timedelta(days=14) # 3rd Monday will be CANCELLED
    mon_resched = last_monday                       # 4th Monday will be RESCHEDULED to yesterday (if < today) or +1 day

    # Configure semester boundaries & holiday
    cal_res = client.put(
        "/api/v1/timetable/settings/calendar",
        json={
            "semester_start": (mon_4w_ago - timedelta(days=3)).isoformat(),
            "semester_end": (today + timedelta(days=30)).isoformat(),
            "holidays": [mon_holiday.isoformat()],
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert cal_res.status_code == 200

    tt = client.post(
        "/api/v1/timetable/entries",
        json={
            "subject_id": subj["id"],
            "faculty_id": f1["id"],
            "classroom": "LH-201",
            "department": "ECE",
            "year": 2,
            "section": "A",
            "semester": 4,
            "day_of_week": 0,  # Monday
            "lecture_number": 1,
            "start_time": "09:00:00",
            "end_time": "10:00:00",
            "effective_from": mon_4w_ago.isoformat(),
            "effective_until": mon_resched.isoformat(),
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert tt.status_code == 201
    tt_id = tt.json()["id"]

    # Cancel 3rd Monday
    assert client.post(
        "/api/v1/timetable/changes/cancel",
        json={"timetable_entry_id": tt_id, "lecture_date": mon_cancelled.isoformat(), "reason": "Convocation"},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).status_code == 201

    # Reschedule 4th Monday to 2 days later (still <= last_monday + 2 <= today)
    resched_target = mon_resched + timedelta(days=2)
    assert client.post(
        "/api/v1/timetable/changes/reschedule",
        json={
            "timetable_entry_id": tt_id,
            "lecture_date": mon_resched.isoformat(),
            "proposed_date": resched_target.isoformat(),
            "proposed_start_time": "14:00:00",
            "proposed_end_time": "15:00:00",
            "reason": "Extra lab",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    ).status_code == 201

    # Materialize via API -> should create ONLY the 1st Monday (holiday skipped, 3rd & 4th already exist)
    m1 = client.post(
        "/api/v1/timetable/sessions/materialize?department=ECE&year=2&section=A",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert m1.status_code == 200
    assert m1.json()["materialized_count"] >= 1

    # Running materialization again must be idempotent (0 new sessions)
    m2 = client.post(
        "/api/v1/timetable/sessions/materialize?department=ECE&year=2&section=A",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert m2.status_code == 200
    assert m2.json()["materialized_count"] == 0

    # Mark attendance on 1st Monday and verify it is preserved
    ls_first = db_session.execute(
        select(LectureSession).where(
            LectureSession.timetable_entry_id == uuid.UUID(tt_id),
            LectureSession.original_date == mon_4w_ago,
        )
    ).scalar_one()
    db_session.add(
        AttendanceRecord(
            student_id=uuid.UUID(stu_res["id"]),
            camera_id=cam.id,
            attendance_date=ls_first.lecture_date,
            session_label=ls_first.session_label,
            timetable_entry_id=ls_first.timetable_entry_id,
            lecture_session_id=ls_first.id,
            subject_id=ls_first.subject_id,
            conducted_by_faculty_id=ls_first.actual_faculty_id,
            status="PRESENT",
            similarity=0.95,
            method="AUTO",
        )
    )
    db_session.commit()

    # Check student summary: 1st Monday + 4th Monday (rescheduled to resched_target < today) = 2 eligible, 1 attended
    # Holiday and Cancelled are excluded!
    sum_res = client.get("/api/v1/attendance/me/summary", headers=_auth_header(stu_user)).json()
    assert sum_res["total_eligible_lectures"] == 2
    assert sum_res["total_attended"] == 1
    assert sum_res["overall_percentage"] == 50.0

    # Check history: rescheduled session uses updated date & time, cancelled & holiday are absent
    hist = client.get(f"/api/v1/attendance/me/history?subject_id={subj['id']}", headers=_auth_header(stu_user)).json()
    assert len(hist) == 2
    dates_in_hist = {h["lecture_date"] for h in hist}
    assert mon_4w_ago.isoformat() in dates_in_hist
    assert resched_target.isoformat() in dates_in_hist
    assert mon_holiday.isoformat() not in dates_in_hist
    assert mon_cancelled.isoformat() not in dates_in_hist

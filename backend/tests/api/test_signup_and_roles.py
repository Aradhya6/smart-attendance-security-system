"""
Tests for multi-role signup (ADMIN, SECURITY, STUDENT), role-scoped endpoints,
and RBAC isolation across Admin, Security, and Student portals.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from unittest.mock import patch

import numpy as np
import pytest

from backend.app.core.rate_limit import reset_limiter
from backend.app.models.attendance import AttendanceRecord
from backend.app.models.camera import Camera
from backend.app.models.student import Student


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    reset_limiter()
    yield
    reset_limiter()


def test_signup_validation_errors(client):
    # Invalid role
    res_role = client.post(
        "/api/v1/auth/signup",
        json={
            "username": "badrole_user",
            "email": "badrole@campus.edu",
            "password": "Password123!",
            "role": "SUPERUSER",
        },
    )
    assert res_role.status_code == 400

    # Invalid / missing email
    res_bad_email = client.post(
        "/api/v1/auth/signup",
        json={
            "username": "bademail_user",
            "email": "not-an-email",
            "password": "Password123!",
            "role": "ADMIN",
        },
    )
    assert res_bad_email.status_code == 400

    # Short password
    res_pw = client.post(
        "/api/v1/auth/signup",
        json={
            "username": "shortpw_user",
            "email": "shortpw@campus.edu",
            "password": "123",
            "role": "ADMIN",
        },
    )
    assert res_pw.status_code == 400

    # Student missing student_id
    res_no_sid = client.post(
        "/api/v1/auth/signup",
        json={
            "username": "stu_missing_id",
            "email": "missing_sid@campus.edu",
            "password": "Password123!",
            "role": "STUDENT",
        },
    )
    assert res_no_sid.status_code == 400

    # Student with unknown student_id
    res_unknown_sid = client.post(
        "/api/v1/auth/signup",
        json={
            "username": "stu_unknown_id",
            "email": "unknown_sid@campus.edu",
            "password": "Password123!",
            "role": "STUDENT",
            "student_id": "NO-SUCH-STU-999",
        },
    )
    assert res_unknown_sid.status_code == 404


def test_admin_signup_and_dashboard_access(client):
    uname = f"admin_{uuid.uuid4().hex[:6]}"
    email = f"{uname}@campus.edu"
    res = client.post(
        "/api/v1/auth/signup",
        json={
            "username": uname,
            "password": "AdminSignup123!",
            "email": email,
            "role": "ADMIN",
        },
    )
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "ADMIN"
    assert me.json()["email"] == email

    dash = client.get("/api/v1/dashboard/summary", headers=headers)
    assert dash.status_code == 200

    students = client.get("/api/v1/students", headers=headers)
    assert students.status_code == 200

    # Duplicate username -> 409
    dup = client.post(
        "/api/v1/auth/signup",
        json={
            "username": uname,
            "email": f"other_{uname}@campus.edu",
            "password": "AdminSignup123!",
            "role": "ADMIN",
        },
    )
    assert dup.status_code == 409

    # Duplicate email (case-insensitive) -> 409
    dup_email = client.post(
        "/api/v1/auth/signup",
        json={
            "username": f"other_{uname}",
            "email": email.upper(),
            "password": "AdminSignup123!",
            "role": "SECURITY",
        },
    )
    assert dup_email.status_code == 409


def test_security_signup_permissions_and_worker_mode_guard(client, db_session):
    cam_id = uuid.uuid4()
    cam = Camera(
        id=cam_id,
        name=f"CabinCam-{cam_id.hex[:5]}",
        location="Director Cabin",
        source_type="WEBCAM",
        source_url="0",
        enabled=True,
        status="ONLINE",
    )
    db_session.add(cam)
    db_session.flush()

    uname = f"sec_{uuid.uuid4().hex[:6]}"
    res = client.post(
        "/api/v1/auth/signup",
        json={
            "username": uname,
            "email": f"{uname}@campus.edu",
            "password": "SecuritySignup123!",
            "role": "SECURITY",
        },
    )
    assert res.status_code == 201, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "SECURITY"

    # Allowed on security, alerts, blacklist, cameras
    assert client.get("/api/v1/security/summary", headers=headers).status_code == 200
    assert client.get("/api/v1/alerts", headers=headers).status_code == 200
    assert client.get("/api/v1/blacklist", headers=headers).status_code == 200
    assert client.get("/api/v1/cameras", headers=headers).status_code == 200

    # Forbidden on student management & attendance records
    assert client.get("/api/v1/students", headers=headers).status_code == 403
    assert client.get("/api/v1/attendance", headers=headers).status_code == 403

    # Forbidden from starting attendance worker, allowed for security worker
    assert (
        client.post(f"/api/v1/recognition/workers/{cam_id}/start?mode=attendance", headers=headers).status_code
        == 403
    )

    class MockWebcamSource:
        def __init__(self, camera_index=0):
            self._opened = False

        def open(self):
            self._opened = True
            return True

        def is_open(self):
            return self._opened

        def read_frame(self):
            return True, np.zeros((480, 640, 3), dtype=np.uint8)

        def release(self):
            self._opened = False

    with patch("backend.app.cameras.webcam.WebcamSource", side_effect=MockWebcamSource):
        start_res = client.post(
            f"/api/v1/recognition/workers/{cam_id}/start?mode=security",
            headers=headers,
        )
        assert start_res.status_code == 200
        assert start_res.json()["mode"] == "security"
        stop_res = client.post(f"/api/v1/recognition/workers/{cam_id}/stop", headers=headers)
        assert stop_res.status_code == 200


def test_student_signup_links_record_and_scopes_access(client, db_session):
    cam = Camera(
        id=uuid.uuid4(),
        name=f"HallCam-{uuid.uuid4().hex[:5]}",
        location="Lecture Hall A",
        source_type="WEBCAM",
        source_url="0",
        enabled=True,
        status="ONLINE",
    )
    stu_me = Student(
        id=uuid.uuid4(),
        student_id=f"STU-ME-{uuid.uuid4().hex[:5]}",
        name="Meera Patel",
        department="CSE",
        year=2,
        status="ACTIVE",
        consent_given_at=datetime.now(timezone.utc),
    )
    stu_other = Student(
        id=uuid.uuid4(),
        student_id=f"STU-OT-{uuid.uuid4().hex[:5]}",
        name="Other Student",
        department="ECE",
        year=3,
        status="ACTIVE",
        consent_given_at=datetime.now(timezone.utc),
    )
    db_session.add_all([cam, stu_me, stu_other])
    db_session.flush()

    att_mine = AttendanceRecord(
        id=uuid.uuid4(),
        student_id=stu_me.id,
        camera_id=cam.id,
        attendance_date=date.today(),
        session_label="CS101",
        marked_at=datetime.now(timezone.utc),
        status="PRESENT",
        similarity=0.92,
        method="AUTO",
    )
    att_other = AttendanceRecord(
        id=uuid.uuid4(),
        student_id=stu_other.id,
        camera_id=cam.id,
        attendance_date=date.today(),
        session_label="EC201",
        marked_at=datetime.now(timezone.utc),
        status="PRESENT",
        similarity=0.89,
        method="AUTO",
    )
    db_session.add_all([att_mine, att_other])
    db_session.flush()

    uname = f"stu_{uuid.uuid4().hex[:6]}"
    res = client.post(
        "/api/v1/auth/signup",
        json={
            "username": uname,
            "email": f"{uname}@campus.edu",
            "password": "StudentSignup123!",
            "role": "STUDENT",
            "student_id": stu_me.student_id,
        },
    )
    assert res.status_code == 201, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}

    # Duplicate student link -> 409
    dup_link = client.post(
        "/api/v1/auth/signup",
        json={
            "username": f"{uname}_2",
            "email": f"{uname}_2@campus.edu",
            "password": "StudentSignup123!",
            "role": "STUDENT",
            "student_id": stu_me.student_id,
        },
    )
    assert dup_link.status_code == 409

    # Own profile & attendance
    prof = client.get("/api/v1/students/me", headers=headers)
    assert prof.status_code == 200
    assert prof.json()["student_id"] == stu_me.student_id
    assert prof.json()["name"] == "Meera Patel"

    att_res = client.get("/api/v1/attendance/me", headers=headers)
    assert att_res.status_code == 200
    items = att_res.json()
    assert len(items) == 1
    assert items[0]["student_id"] == stu_me.student_id
    assert items[0]["session_label"] == "CS101"

    # Strictly forbidden from admin/security endpoints
    assert client.get("/api/v1/dashboard/summary", headers=headers).status_code == 403
    assert client.get("/api/v1/students", headers=headers).status_code == 403
    assert client.get("/api/v1/attendance", headers=headers).status_code == 403
    assert client.get("/api/v1/alerts", headers=headers).status_code == 403
    assert client.get("/api/v1/security/summary", headers=headers).status_code == 403
    assert client.get("/api/v1/blacklist", headers=headers).status_code == 403

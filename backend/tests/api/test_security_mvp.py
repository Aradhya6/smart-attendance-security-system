"""
End-to-End PostgreSQL-backed tests for the Security MVP:
  1. RBAC protection on /alerts, /blacklist, /security/*
  2. Blacklist photo enrollment (valid, invalid image, quality, no face, multi-face, duplicate)
  3. Security recognition flow (student vs blacklist vs unknown) via /security/identify
  4. Deduplicated security alerts & detection events
  5. Alert acknowledge & resolve lifecycle
  6. Blacklist deactivation prevents future blacklist recognition
  7. Tracking history & security summary KPIs
  8. Camera worker security mode & attendance non-regression
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import patch

import cv2
import numpy as np
import pytest
from sqlalchemy import select, text

from backend.app.db.repositories import face_repo
from backend.app.models.attendance import AttendanceRecord
from backend.app.models.blacklist import BlacklistEntry
from backend.app.models.camera import Camera
from backend.app.models.face_embedding import FaceEmbedding
from backend.app.models.security_alert import SecurityAlert
from backend.app.models.student import Student
from backend.app.vision.detector import DetectedFace
from backend.app.vision.embedder import EMBEDDING_DIM, EmbeddingResult


def _make_jpeg(width: int = 320, height: int = 320, seed: int = 1) -> bytes:
    """Create a synthetic high-contrast JPEG image that passes quality validation."""
    rng = np.random.default_rng(seed)
    img = np.full((height, width, 3), 130, dtype=np.uint8)
    # Add high-contrast facial features & texture so Laplacian blur check passes
    cv2.circle(img, (width // 2, height // 2), 70, (215, 215, 215), -1)
    cv2.circle(img, (width // 2 - 24, height // 2 - 15), 10, (25, 25, 25), -1)
    cv2.circle(img, (width // 2 + 24, height // 2 - 15), 10, (25, 25, 25), -1)
    cv2.line(img, (width // 2 - 24, height // 2 + 25), (width // 2 + 24, height // 2 + 25), (30, 30, 30), 4)
    noise = rng.integers(0, 12, size=(40, 40, 3), dtype=np.uint8)
    img[10:50, 10:50] = np.clip(img[10:50, 10:50].astype(np.int16) + noise, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _unit_vec(index: int) -> np.ndarray:
    """Return an exact orthogonal 512-d unit float32 vector for deterministic cosine similarity."""
    vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    vec[index % EMBEDDING_DIM] = 1.0
    return vec


def _fake_face(x1=80, y1=80, x2=220, y2=240) -> DetectedFace:
    return DetectedFace(bbox=[x1, y1, x2, y2], landmarks=None, det_score=0.96, _raw=None)


# ---------------------------------------------------------------------------
# 1. RBAC
# ---------------------------------------------------------------------------

def test_security_endpoints_require_authentication(client):
    assert client.get("/api/v1/alerts").status_code == 401
    assert client.get("/api/v1/blacklist").status_code == 401
    assert client.get("/api/v1/security/summary").status_code == 401
    assert client.get("/api/v1/security/events").status_code == 401
    assert client.get("/api/v1/security/tracking").status_code == 401


def test_operator_cannot_modify_blacklist(client, operator_token):
    jpeg = _make_jpeg()
    res_post = client.post(
        "/api/v1/blacklist",
        data={"full_name": "Blocked User", "reason": "Trespassing", "severity": "HIGH"},
        files={"photo": ("face.jpg", jpeg, "image/jpeg")},
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert res_post.status_code == 403

    res_deact = client.post(
        f"/api/v1/blacklist/{uuid.uuid4()}/deactivate",
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert res_deact.status_code == 403


# ---------------------------------------------------------------------------
# 2. Blacklist photo enrollment validation & duplicate protection
# ---------------------------------------------------------------------------

def test_blacklist_enrollment_rejects_bad_images(client, admin_token):
    # Invalid bytes
    res_bad = client.post(
        "/api/v1/blacklist",
        data={"full_name": "Bad Image", "reason": "Test", "severity": "CRITICAL"},
        files={"photo": ("bad.jpg", b"not-an-image", "image/jpeg")},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_bad.status_code == 400

    # Too small image (fails validate_image_quality)
    small_img = np.full((80, 80, 3), 128, dtype=np.uint8)
    ok, small_buf = cv2.imencode(".jpg", small_img)
    assert ok
    res_small = client.post(
        "/api/v1/blacklist",
        data={"full_name": "Small Image", "reason": "Test", "severity": "CRITICAL"},
        files={"photo": ("small.jpg", small_buf.tobytes(), "image/jpeg")},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_small.status_code == 422

    # Valid quality image, but no face detected
    jpeg = _make_jpeg()
    with patch("backend.app.vision.detector.detect_single_face", return_value=(None, "NO_FACE")):
        res_no_face = client.post(
            "/api/v1/blacklist",
            data={"full_name": "No Face", "reason": "Test", "severity": "CRITICAL"},
            files={"photo": ("noface.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
    assert res_no_face.status_code == 422

    # Multiple faces detected
    with patch("backend.app.vision.detector.detect_single_face", return_value=(None, "MULTIPLE_FACES")):
        res_multi = client.post(
            "/api/v1/blacklist",
            data={"full_name": "Multi Face", "reason": "Test", "severity": "CRITICAL"},
            files={"photo": ("multi.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
    assert res_multi.status_code == 422


def test_blacklist_enrollment_success_and_duplicate_checks(client, admin_token, db_session):
    jpeg = _make_jpeg()
    vec_bl = _unit_vec(10)
    emb_res = EmbeddingResult(vector=vec_bl, det_score=0.97, quality_score=0.88)

    with (
        patch("backend.app.vision.detector.detect_single_face", return_value=(_fake_face(), "OK")),
        patch("backend.app.vision.embedder.embed_face", return_value=emb_res),
    ):
        res1 = client.post(
            "/api/v1/blacklist",
            data={
                "full_name": "Vikram Threat",
                "reason": "Unauthorized entry",
                "severity": "CRITICAL",
                "category": "INTRUDER",
                "notes": "Gate incident",
            },
            files={"photo": ("threat.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res1.status_code == 201, res1.text
        body = res1.json()
        assert body["full_name"] == "Vikram Threat"
        assert body["status"] == "ACTIVE"
        assert body["has_face_embedding"] is True
        assert body["embedding_count"] == 1
        assert "embedding" not in body

        entry_uuid = uuid.UUID(body["id"])
        db_embs = db_session.execute(
            select(FaceEmbedding).where(FaceEmbedding.blacklist_entry_id == entry_uuid)
        ).scalars().all()
        assert len(db_embs) == 1
        assert db_embs[0].is_active is True

        # Duplicate active name -> 409
        res_dup_name = client.post(
            "/api/v1/blacklist",
            data={"full_name": "vikram threat", "reason": "Duplicate", "severity": "HIGH"},
            files={"photo": ("threat2.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res_dup_name.status_code == 409

        # Different name, same face embedding -> 409
        res_dup_face = client.post(
            "/api/v1/blacklist",
            data={"full_name": "Alias Threat", "reason": "Same face", "severity": "HIGH"},
            files={"photo": ("threat3.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res_dup_face.status_code == 409


# ---------------------------------------------------------------------------
# 3. End-to-End Recognition -> Alert Dedup -> Resolution -> Deactivation
# ---------------------------------------------------------------------------

def test_end_to_end_security_mvp_workflow(client, admin_token, operator_token, db_session):
    cam = Camera(
        id=uuid.uuid4(),
        name=f"SecGate-{uuid.uuid4().hex[:5]}",
        location="North Security Gate",
        source_type="WEBCAM",
        source_url="0",
        enabled=True,
        status="ONLINE",
    )
    student = Student(
        id=uuid.uuid4(),
        student_id=f"SEC-STU-{uuid.uuid4().hex[:5]}",
        name="Ananya Sharma",
        department="ECE",
        year=3,
        status="ACTIVE",
        consent_given_at=datetime.now(timezone.utc),
    )
    db_session.add_all([cam, student])
    db_session.flush()

    vec_student = _unit_vec(1)
    vec_blacklist = _unit_vec(2)
    vec_unknown = _unit_vec(3)

    face_repo.add_embeddings(db_session, [vec_student], student_id=student.id)
    db_session.commit()

    jpeg = _make_jpeg()

    # Step 1: Enroll blacklist entry with photo
    with (
        patch("backend.app.vision.detector.detect_single_face", return_value=(_fake_face(), "OK")),
        patch(
            "backend.app.vision.embedder.embed_face",
            return_value=EmbeddingResult(vector=vec_blacklist, det_score=0.96, quality_score=0.85),
        ),
    ):
        res_bl = client.post(
            "/api/v1/blacklist",
            data={"full_name": "Rohan Intruder", "reason": "Banned visitor", "severity": "CRITICAL"},
            files={"photo": ("intruder.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res_bl.status_code == 201
        bl_id = res_bl.json()["id"]

    # Step 2: Scan enrolled student -> RECOGNIZED, no alert, no attendance record created
    att_before = db_session.execute(select(AttendanceRecord)).scalars().all()
    with (
        patch("backend.app.vision.pipeline.detect_faces", return_value=[_fake_face()]),
        patch(
            "backend.app.vision.pipeline.embed_face",
            return_value=EmbeddingResult(vector=vec_student, det_score=0.96, quality_score=0.9),
        ),
    ):
        res_stu = client.post(
            "/api/v1/security/identify",
            data={"camera_id": str(cam.id)},
            files={"photo": ("stu.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {operator_token}"},
        )
    assert res_stu.status_code == 200
    stu_data = res_stu.json()
    assert len(stu_data["faces"]) == 1
    assert stu_data["faces"][0]["kind"] == "STUDENT"
    assert stu_data["faces"][0]["person_name"] == "Ananya Sharma"
    assert stu_data["alerts"] == []
    att_after = db_session.execute(select(AttendanceRecord)).scalars().all()
    assert len(att_after) == len(att_before)

    # Step 3: Scan blacklisted person twice -> BLACKLISTED_PERSON alert created once and deduplicated
    with (
        patch("backend.app.vision.pipeline.detect_faces", return_value=[_fake_face()]),
        patch(
            "backend.app.vision.pipeline.embed_face",
            return_value=EmbeddingResult(vector=vec_blacklist, det_score=0.96, quality_score=0.9),
        ),
    ):
        res_scan_bl_1 = client.post(
            "/api/v1/security/identify",
            data={"camera_id": str(cam.id)},
            files={"photo": ("bl1.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {operator_token}"},
        )
        res_scan_bl_2 = client.post(
            "/api/v1/security/identify",
            data={"camera_id": str(cam.id)},
            files={"photo": ("bl2.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {operator_token}"},
        )
    assert res_scan_bl_1.status_code == 200
    assert res_scan_bl_1.json()["faces"][0]["kind"] == "BLACKLISTED"
    assert len(res_scan_bl_1.json()["alerts"]) == 1
    assert res_scan_bl_2.status_code == 200
    assert res_scan_bl_2.json()["faces"][0]["kind"] == "BLACKLISTED"

    # Verify DB has exactly 1 unresolved BLACKLISTED_PERSON alert for this camera with occurrence_count == 2
    alerts_res = client.get(
        "/api/v1/alerts",
        params={"status": "NEW", "severity": "CRITICAL"},
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert alerts_res.status_code == 200
    bl_alerts = [
        a for a in alerts_res.json()
        if a["camera_id"] == str(cam.id) and a["alert_type"] == "BLACKLISTED_PERSON"
    ]
    assert len(bl_alerts) == 1
    assert bl_alerts[0]["occurrence_count"] == 2
    assert bl_alerts[0]["person_name"] == "Rohan Intruder"
    alert_id = bl_alerts[0]["id"]

    # Step 4: Scan unknown face -> UNKNOWN_PERSON alert
    with (
        patch("backend.app.vision.pipeline.detect_faces", return_value=[_fake_face()]),
        patch(
            "backend.app.vision.pipeline.embed_face",
            return_value=EmbeddingResult(vector=vec_unknown, det_score=0.96, quality_score=0.9),
        ),
    ):
        res_unk = client.post(
            "/api/v1/security/identify",
            data={"camera_id": str(cam.id)},
            files={"photo": ("unk.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {operator_token}"},
        )
    assert res_unk.status_code == 200
    assert res_unk.json()["faces"][0]["kind"] == "UNKNOWN"
    assert len(res_unk.json()["alerts"]) == 1

    # Step 5: Events, tracking, and summary endpoints
    ev_res = client.get(
        "/api/v1/security/events",
        params={"camera_id": str(cam.id), "limit": 20},
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert ev_res.status_code == 200
    event_types = {e["event_type"] for e in ev_res.json()}
    assert {"RECOGNIZED", "BLACKLISTED", "UNKNOWN"}.issubset(event_types)

    trk_res = client.get(
        "/api/v1/security/tracking",
        params={"q": "Rohan"},
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert trk_res.status_code == 200
    assert any(r["person_name"] == "Rohan Intruder" and r["camera_id"] == str(cam.id) for r in trk_res.json())

    sum_res = client.get(
        "/api/v1/security/summary",
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert sum_res.status_code == 200
    assert sum_res.json()["active_alerts"] >= 2
    assert sum_res.json()["active_blacklist"] >= 1

    # Step 6: Acknowledge -> Resolve alert (cannot re-acknowledge resolved)
    ack_res = client.post(
        f"/api/v1/alerts/{alert_id}/acknowledge",
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert ack_res.status_code == 200
    assert ack_res.json()["status"] == "ACKNOWLEDGED"

    resolve_res = client.post(
        f"/api/v1/alerts/{alert_id}/resolve",
        json={"resolution_note": "Escorted out"},
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["status"] == "RESOLVED"
    assert resolve_res.json()["resolution_note"] == "Escorted out"

    re_ack = client.post(
        f"/api/v1/alerts/{alert_id}/acknowledge",
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert re_ack.status_code == 400

    # Step 7: Deactivate blacklist entry -> inactive entry is NOT recognized
    deact_res = client.post(
        f"/api/v1/blacklist/{bl_id}/deactivate",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert deact_res.status_code == 200
    assert deact_res.json()["status"] == "INACTIVE"

    with (
        patch("backend.app.vision.pipeline.detect_faces", return_value=[_fake_face()]),
        patch(
            "backend.app.vision.pipeline.embed_face",
            return_value=EmbeddingResult(vector=vec_blacklist, det_score=0.96, quality_score=0.9),
        ),
    ):
        res_after_deact = client.post(
            "/api/v1/security/identify",
            data={"camera_id": str(cam.id)},
            files={"photo": ("bl_after.jpg", jpeg, "image/jpeg")},
            headers={"Authorization": f"Bearer {operator_token}"},
        )
    assert res_after_deact.status_code == 200
    assert res_after_deact.json()["faces"][0]["kind"] == "UNKNOWN"


# ---------------------------------------------------------------------------
# 4. Camera Worker Security Mode
# ---------------------------------------------------------------------------

def test_camera_worker_security_mode_start_and_stop(client, admin_token, db_session):
    cam_id = uuid.uuid4()
    cam = Camera(
        id=cam_id,
        name=f"SecWorkerCam-{cam_id.hex[:6]}",
        location="Main Lobby",
        source_type="WEBCAM",
        source_url="0",
        enabled=True,
        status="ONLINE",
    )
    db_session.add(cam)
    db_session.flush()

    class MockWebcamSource:
        def __init__(self, camera_index=0):
            self.camera_index = camera_index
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
        res_start = client.post(
            f"/api/v1/recognition/workers/{cam_id}/start?mode=security",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res_start.status_code == 200
        assert res_start.json()["status"] == "RUNNING"
        assert res_start.json()["mode"] == "security"

        from backend.app.cameras.manager import camera_manager
        worker = camera_manager.get_worker(cam_id)
        assert worker is not None
        assert worker.mode == "security"
        assert worker._on_confirmed == []

        res_list = client.get(
            "/api/v1/recognition/workers",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res_list.status_code == 200
        assert any(
            w["camera_id"] == str(cam_id) and w["mode"] == "security" and w["status"] == "RUNNING"
            for w in res_list.json()
        )

        res_stop = client.post(
            f"/api/v1/recognition/workers/{cam_id}/stop",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res_stop.status_code == 200
        assert res_stop.json()["status"] == "STOPPED"

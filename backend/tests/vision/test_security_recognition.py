"""
Tests for ArcFace + pgvector Security recognition and DB integrity fixes (Phase A).

Verifies:
  1. Enrolled STUDENT recognized cleanly (RECOGNIZED event, no alert, green box).
  2. Enrolled BLACKLISTED person matched cleanly (BLACKLISTED event, CRITICAL alert).
  3. UNKNOWN identity classification (below threshold, no candidates, or embed failure).
  4. Top-2 ambiguity rejection (gap < margin -> UNKNOWN).
  5. Inactive student / blacklist entry downgraded to UNKNOWN and excluded from queries.
  6. Per-track event logging cooldown prevents duplicate DB writes on consecutive frames.
  7. DetectionService maps STUDENT -> RECOGNIZED for detection_events CHECK constraint.
  8. Attendance VisionPipeline regression preservation.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np


def _make_face(x1=100, y1=100, x2=220, y2=220, score=0.95):
    from backend.app.vision.detector import DetectedFace

    return DetectedFace(
        bbox=[x1, y1, x2, y2],
        landmarks=None,
        det_score=score,
        _raw=None,
    )


def _make_emb(seed: int = 10):
    from backend.app.vision.embedder import EMBEDDING_DIM, EmbeddingResult

    rng = np.random.default_rng(seed)
    vec = rng.standard_normal(EMBEDDING_DIM).astype(np.float32)
    vec = (vec / np.linalg.norm(vec)).astype(np.float32)
    return EmbeddingResult(vector=vec, det_score=0.95, quality_score=0.9)


def _blank_frame(h=480, w=640):
    return np.zeros((h, w, 3), dtype=np.uint8)


def _mock_session_factory(get_return=None):
    db = MagicMock()
    db.__enter__ = MagicMock(return_value=db)
    db.__exit__ = MagicMock(return_value=False)
    db.get = MagicMock(return_value=get_return)
    return MagicMock(return_value=db), db


class TestSecurityVisionRecognition:
    def test_recognized_student_logs_recognized_event_and_no_alert(self):
        from backend.app.vision.pipeline import SecurityVisionPipeline

        student_uuid = uuid.uuid4()
        student_row = SimpleNamespace(
            id=student_uuid,
            student_id="STU-101",
            name="Alice Verma",
            status="ACTIVE",
        )
        factory, _ = _mock_session_factory(get_return=student_row)
        pipeline = SecurityVisionPipeline(
            db_session_factory=factory,
            threshold=0.50,
            margin=0.05,
        )

        face = _make_face()
        emb = _make_emb(1)

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=[face]),
            patch("backend.app.vision.pipeline.embed_face", return_value=emb),
            patch("backend.app.db.repositories.face_repo.nearest", return_value=[(student_uuid, None, 0.88)]),
            patch("backend.app.vision.pipeline.log_detection_event") as mock_log,
            patch("backend.app.vision.pipeline.upsert_security_alert") as mock_alert,
        ):
            annotated, events = pipeline.process_frame(
                _blank_frame(),
                camera_id=str(uuid.uuid4()),
                camera_location="Main Gate",
            )

        assert events == []
        mock_alert.assert_not_called()
        mock_log.assert_called_once()
        kwargs = mock_log.call_args.kwargs
        assert kwargs["event_type"] == "RECOGNIZED"
        assert kwargs["person_name"] == "Alice Verma"
        assert kwargs["student_id"] == student_uuid
        assert kwargs["blacklist_entry_id"] is None
        assert kwargs["bbox"] == [100, 100, 220, 220]
        assert isinstance(annotated, np.ndarray)

    def test_blacklisted_person_triggers_critical_alert_and_blacklisted_event(self):
        from backend.app.vision.pipeline import SecurityVisionPipeline

        bl_uuid = uuid.uuid4()
        bl_row = SimpleNamespace(
            id=bl_uuid,
            full_name="Intruder X",
            status="ACTIVE",
        )
        factory, _ = _mock_session_factory(get_return=bl_row)
        pipeline = SecurityVisionPipeline(
            db_session_factory=factory,
            threshold=0.50,
            margin=0.05,
        )

        cam_id = str(uuid.uuid4())
        face = _make_face()
        emb = _make_emb(2)

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=[face]),
            patch("backend.app.vision.pipeline.embed_face", return_value=emb),
            patch("backend.app.db.repositories.face_repo.nearest", return_value=[(None, bl_uuid, 0.91)]),
            patch("backend.app.vision.pipeline.log_detection_event") as mock_log,
            patch(
                "backend.app.vision.pipeline.upsert_security_alert",
                return_value={"alert_type": "BLACKLISTED_PERSON", "severity": "CRITICAL"},
            ) as mock_alert,
        ):
            _, events = pipeline.process_frame(_blank_frame(), camera_id=cam_id, camera_location="North Gate")

        assert len(events) == 1
        assert events[0]["alert_type"] == "BLACKLISTED_PERSON"
        mock_log.assert_called_once()
        assert mock_log.call_args.kwargs["event_type"] == "BLACKLISTED"
        assert mock_log.call_args.kwargs["blacklist_entry_id"] == bl_uuid
        mock_alert.assert_called_once()
        assert mock_alert.call_args.kwargs["alert_type"] == "BLACKLISTED_PERSON"
        assert mock_alert.call_args.kwargs["severity"] == "CRITICAL"
        assert mock_alert.call_args.kwargs["blacklist_entry_id"] == bl_uuid
        assert mock_alert.call_args.kwargs["similarity"] == 0.91

    def test_unknown_below_threshold_triggers_medium_alert(self):
        from backend.app.vision.pipeline import SecurityVisionPipeline

        factory, _ = _mock_session_factory()
        pipeline = SecurityVisionPipeline(
            db_session_factory=factory,
            threshold=0.50,
            margin=0.05,
        )

        cam_id = str(uuid.uuid4())
        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=[_make_face()]),
            patch("backend.app.vision.pipeline.embed_face", return_value=_make_emb(3)),
            patch("backend.app.db.repositories.face_repo.nearest", return_value=[(uuid.uuid4(), None, 0.34)]),
            patch("backend.app.vision.pipeline.log_detection_event") as mock_log,
            patch(
                "backend.app.vision.pipeline.upsert_security_alert",
                return_value={"alert_type": "UNKNOWN_PERSON", "severity": "MEDIUM"},
            ) as mock_alert,
        ):
            _, events = pipeline.process_frame(_blank_frame(), camera_id=cam_id)

        assert len(events) == 1
        assert events[0]["alert_type"] == "UNKNOWN_PERSON"
        assert mock_log.call_args.kwargs["event_type"] == "UNKNOWN"
        assert mock_alert.call_args.kwargs["alert_type"] == "UNKNOWN_PERSON"
        assert mock_alert.call_args.kwargs["severity"] == "MEDIUM"

    def test_ambiguous_top_two_identities_classified_as_unknown(self):
        from backend.app.vision.pipeline import SecurityVisionPipeline

        s1 = uuid.uuid4()
        bl1 = uuid.uuid4()
        factory, _ = _mock_session_factory()
        pipeline = SecurityVisionPipeline(
            db_session_factory=factory,
            threshold=0.50,
            margin=0.05,
        )

        captured = []

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=[_make_face()]),
            patch("backend.app.vision.pipeline.embed_face", return_value=_make_emb(4)),
            patch(
                "backend.app.db.repositories.face_repo.nearest",
                return_value=[(s1, None, 0.80), (None, bl1, 0.77)],
            ),
            patch.object(pipeline.tracker, "update", side_effect=lambda d: captured.extend(d) or []),
            patch("backend.app.vision.pipeline.log_detection_event"),
        ):
            pipeline.process_frame(_blank_frame())

        assert len(captured) == 1
        assert captured[0]["kind"] == "UNKNOWN"
        assert captured[0]["is_suspicious"] is True

    def test_embed_failure_falls_back_to_unknown(self):
        from backend.app.vision.pipeline import SecurityVisionPipeline

        factory, _ = _mock_session_factory()
        pipeline = SecurityVisionPipeline(db_session_factory=factory)
        captured = []

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=[_make_face()]),
            patch("backend.app.vision.pipeline.embed_face", return_value=None),
            patch.object(pipeline.tracker, "update", side_effect=lambda d: captured.extend(d) or []),
        ):
            pipeline.process_frame(_blank_frame())

        assert len(captured) == 1
        assert captured[0]["kind"] == "UNKNOWN"
        assert captured[0]["similarity"] == 0.0
        assert captured[0]["is_suspicious"] is True

    def test_inactive_blacklist_or_student_treated_as_unknown(self):
        from backend.app.vision.pipeline import SecurityVisionPipeline

        bl_uuid = uuid.uuid4()
        inactive_bl = SimpleNamespace(
            id=bl_uuid,
            full_name="Old Threat",
            status="INACTIVE",
        )
        factory, _ = _mock_session_factory(get_return=inactive_bl)
        pipeline = SecurityVisionPipeline(db_session_factory=factory, threshold=0.50)
        captured = []

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=[_make_face()]),
            patch("backend.app.vision.pipeline.embed_face", return_value=_make_emb(5)),
            patch("backend.app.db.repositories.face_repo.nearest", return_value=[(None, bl_uuid, 0.93)]),
            patch.object(pipeline.tracker, "update", side_effect=lambda d: captured.extend(d) or []),
        ):
            pipeline.process_frame(_blank_frame())

        assert len(captured) == 1
        assert captured[0]["kind"] == "UNKNOWN"
        assert captured[0]["person_name"] == "Unknown Person"
        assert bl_uuid not in pipeline._name_cache

    def test_event_logging_cooldown_throttles_consecutive_frames(self):
        from backend.app.vision.pipeline import SecurityVisionPipeline

        student_uuid = uuid.uuid4()
        student_row = SimpleNamespace(
            id=student_uuid,
            student_id="STU-202",
            name="Bob",
            status="ACTIVE",
        )
        factory, _ = _mock_session_factory(get_return=student_row)
        pipeline = SecurityVisionPipeline(db_session_factory=factory, threshold=0.50)
        cam_id = str(uuid.uuid4())

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=[_make_face()]),
            patch("backend.app.vision.pipeline.embed_face", return_value=_make_emb(6)),
            patch("backend.app.db.repositories.face_repo.nearest", return_value=[(student_uuid, None, 0.85)]),
            patch("backend.app.vision.pipeline.log_detection_event") as mock_log,
        ):
            pipeline.process_frame(_blank_frame(), camera_id=cam_id)
            pipeline.process_frame(_blank_frame(), camera_id=cam_id)

        mock_log.assert_called_once()


class TestDatabaseIntegrityFixes:
    def test_face_repo_nearest_filters_active_students_and_blacklist(self):
        from backend.app.db.repositories.face_repo import nearest

        db = MagicMock()
        row_sid = uuid.uuid4()
        db.execute.return_value.fetchall.return_value = [
            SimpleNamespace(student_id=row_sid, blacklist_entry_id=None, similarity=0.91)
        ]

        vec = np.ones(512, dtype=np.float32) / np.sqrt(512.0)
        results = nearest(db, vec, k=5)

        assert results == [(row_sid, None, 0.91)]
        sql_text = str(db.execute.call_args_list[-1].args[0].text)
        assert "LEFT JOIN students" in sql_text
        assert "LEFT JOIN blacklist_entries" in sql_text
        assert "s.status = 'ACTIVE'" in sql_text
        assert "b.status = 'ACTIVE'" in sql_text

    def test_deactivate_blacklist_entry_deactivates_embeddings(self):
        from backend.app.db.session import deactivate_blacklist_entry

        entry_id = uuid.uuid4()
        entry = SimpleNamespace(id=entry_id, status="ACTIVE", deactivated_at=None)
        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)
        mock_db.get.return_value = entry

        with (
            patch("backend.app.db.session.SessionLocal", return_value=mock_db),
            patch("backend.app.db.repositories.face_repo.deactivate_for_blacklist", return_value=1) as mock_deact,
        ):
            ok = deactivate_blacklist_entry(str(entry_id))

        assert ok is True
        assert entry.status == "INACTIVE"
        mock_deact.assert_called_once_with(mock_db, entry_id)
        mock_db.commit.assert_called_once()

    def test_detection_service_maps_student_to_recognized_event_type(self):
        from backend.app.services.detection_service import DetectionService
        from backend.app.vision.recognizer import FaceResult

        svc = DetectionService()
        sid = uuid.uuid4()
        cam_id = uuid.uuid4()
        face_res = FaceResult(
            recognized=True,
            kind="STUDENT",
            student_id="STU-1",
            name="Alice",
            similarity=0.89,
            bbox=[10, 20, 110, 120],
            det_score=0.95,
            _student_uuid=sid,
        )

        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)

        with patch("backend.app.db.session.SessionLocal", return_value=mock_db):
            svc.handle_observation("T0001", face_res, cam_id)

        mock_db.execute.assert_called_once()
        params = mock_db.execute.call_args.args[1]
        assert params["event_type"] == "RECOGNIZED"
        assert params["student_id"] == str(sid)

    def test_attendance_vision_pipeline_preserved(self):
        from backend.app.vision.pipeline import VisionPipeline

        sid = uuid.uuid4()
        pipeline = VisionPipeline(
            db_session_factory=MagicMock(),
            threshold=0.50,
            margin=0.05,
            student_id_cache={sid: ("STU-001", "Alice")},
        )

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=[_make_face()]),
            patch("backend.app.vision.pipeline.embed_face", return_value=_make_emb(7)),
            patch.object(pipeline, "_search", return_value=[(sid, None, 0.92)]),
        ):
            results = pipeline.process(_blank_frame())

        assert len(results) == 1
        assert results[0].recognized is True
        assert results[0].kind == "STUDENT"
        assert results[0].student_id == "STU-001"
        assert results[0].name == "Alice"

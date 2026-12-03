"""
Unit tests for the Security module helpers and SecurityService.

These tests run entirely with mocked SQLAlchemy sessions — no live database,
no SQLite, no init_db().  They verify:
  - cosine_similarity correctness
  - FaceRecognizer.__init__ threshold resolution
  - FaceRecognizer.identify against mocked blacklist / registered-persons data
  - _alert_to_dict / _blacklist_to_dict serializers (via unit-patching)
  - upsert_security_alert returns correct dict keys on valid and invalid camera_id
  - log_detection_event skips invalid camera_id silently
  - get_security_summary returns empty dict on DB error
  - SecurityService thin-delegation methods forward arguments correctly
  - SecurityService.get_person_tracking_history returns [] on DB error
  - SecurityService.on_student_observed is callable without side-effects
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


# ---------------------------------------------------------------------------
# cosine_similarity
# ---------------------------------------------------------------------------

from backend.app.vision.recognizer import cosine_similarity, FaceRecognizer


class TestCosineSimilarity:
    def test_identical_vectors_return_one(self):
        v = np.array([1.0, 0.0, 0.0])
        assert abs(cosine_similarity(v, v) - 1.0) < 1e-6

    def test_orthogonal_vectors_return_zero(self):
        v1 = np.array([1.0, 0.0, 0.0])
        v2 = np.array([0.0, 1.0, 0.0])
        assert abs(cosine_similarity(v1, v2)) < 1e-6

    def test_zero_vector_returns_zero(self):
        v1 = np.array([0.0, 0.0, 0.0])
        v2 = np.array([1.0, 0.0, 0.0])
        assert cosine_similarity(v1, v2) == 0.0
        assert cosine_similarity(v2, v1) == 0.0

    def test_antiparallel_vectors_return_minus_one(self):
        v1 = np.array([1.0, 0.0])
        v2 = np.array([-1.0, 0.0])
        assert abs(cosine_similarity(v1, v2) + 1.0) < 1e-6


# ---------------------------------------------------------------------------
# FaceRecognizer.__init__
# ---------------------------------------------------------------------------

class TestFaceRecognizerInit:
    def test_explicit_threshold_stored(self):
        r = FaceRecognizer(threshold=0.75)
        assert r.threshold == 0.75

    def test_default_threshold_resolved_from_settings(self):
        """When threshold=None, it reads from get_settings()."""
        with patch(
            "backend.app.vision.recognizer._get_settings",
            return_value=SimpleNamespace(
                recognition_threshold=0.55,
                recognition_margin=0.05,
                top_k=5,
            ),
        ):
            r = FaceRecognizer()
        assert r.threshold == 0.55


# ---------------------------------------------------------------------------
# FaceRecognizer.identify — ArcFace + pgvector mocked DB calls
# ---------------------------------------------------------------------------

class TestFaceRecognizerIdentify:
    """identify(frame, detected_face) uses embed_face() and face_repo.nearest()."""

    def _make_fake_embedding(self, seed: int = 1):
        from backend.app.vision.embedder import EMBEDDING_DIM, EmbeddingResult

        rng = np.random.default_rng(seed)
        v = rng.standard_normal(EMBEDDING_DIM).astype(np.float32)
        v = (v / np.linalg.norm(v)).astype(np.float32)
        return EmbeddingResult(vector=v, det_score=0.95, quality_score=0.8)

    def _make_db_factory(self, row=None):
        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)
        mock_db.execute.return_value.first.return_value = row
        return MagicMock(return_value=mock_db), mock_db

    def test_unknown_when_missing_detected_face(self):
        frame = np.zeros((112, 112, 3), dtype=np.uint8)
        factory, _ = self._make_db_factory()
        r = FaceRecognizer(threshold=0.5, db_session_factory=factory)
        result = r.identify(frame)
        assert result["kind"] == "UNKNOWN"
        assert result["is_suspicious"] is True
        assert result["person_name"] == "Unknown Person"

    def test_unknown_when_no_pgvector_matches(self):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        factory, _ = self._make_db_factory()
        r = FaceRecognizer(threshold=0.5, db_session_factory=factory)
        with (
            patch("backend.app.vision.recognizer.embed_face", return_value=self._make_fake_embedding()),
            patch("backend.app.db.repositories.face_repo.nearest", return_value=[]),
        ):
            result = r.identify(frame, SimpleNamespace(bbox=[10, 10, 110, 110]))
        assert result["kind"] == "UNKNOWN"
        assert result["is_suspicious"] is True

    def test_identified_as_blacklisted_above_threshold(self):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        bl_id = uuid.uuid4()
        factory, _ = self._make_db_factory(row=SimpleNamespace(full_name="Known Threat"))
        r = FaceRecognizer(threshold=0.5, db_session_factory=factory)
        with (
            patch("backend.app.vision.recognizer.embed_face", return_value=self._make_fake_embedding()),
            patch("backend.app.db.repositories.face_repo.nearest", return_value=[(None, bl_id, 0.89)]),
        ):
            result = r.identify(frame, SimpleNamespace(bbox=[10, 10, 110, 110]))
        assert result["kind"] == "BLACKLISTED"
        assert result["person_id"] == str(bl_id)
        assert result["person_name"] == "Known Threat"
        assert result["is_suspicious"] is True
        assert result["similarity"] >= 0.5

    def test_identified_as_student_above_threshold(self):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        stu_uuid = uuid.uuid4()
        factory, _ = self._make_db_factory(
            row=SimpleNamespace(id=stu_uuid, student_id="STU-001", name="Alice")
        )
        r = FaceRecognizer(threshold=0.5, db_session_factory=factory)
        with (
            patch("backend.app.vision.recognizer.embed_face", return_value=self._make_fake_embedding()),
            patch("backend.app.db.repositories.face_repo.nearest", return_value=[(stu_uuid, None, 0.87)]),
        ):
            result = r.identify(frame, SimpleNamespace(bbox=[10, 10, 110, 110]))
        assert result["kind"] == "STUDENT"
        assert result["student_id"] == "STU-001"
        assert result["person_name"] == "Alice"
        assert result["is_suspicious"] is False
        assert result["similarity"] >= 0.5

    def test_identify_result_has_required_keys(self):
        frame = np.zeros((112, 112, 3), dtype=np.uint8)
        factory, _ = self._make_db_factory()
        r = FaceRecognizer(threshold=0.5, db_session_factory=factory)
        result = r.identify(frame, None)
        for key in ("kind", "person_id", "person_name", "similarity", "is_suspicious"):
            assert key in result, f"Missing key: {key}"


# ---------------------------------------------------------------------------
# upsert_security_alert — return value contract
# ---------------------------------------------------------------------------

class TestUpsertSecurityAlert:
    """
    upsert_security_alert() runs a raw SQL upsert against PostgreSQL.
    We mock SessionLocal so no live DB is needed; we verify:
      - return dict always contains the five caller-supplied keys
      - invalid camera_id (non-UUID) returns {}
    """

    def _call(self, camera_id="00000000-0000-0000-0000-000000000001"):
        from backend.app.db.session import upsert_security_alert

        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)
        mock_db.execute.return_value = MagicMock()

        with patch("backend.app.db.session.SessionLocal", return_value=mock_db):
            return upsert_security_alert(
                alert_type="UNKNOWN_PERSON",
                severity="MEDIUM",
                camera_id=camera_id,
                camera_location="Gate 1",
                person_name="Unknown Person",
                dedup_key="UNKNOWN_PERSON:cam:Unknown Person",
            )

    def test_returns_dict_with_required_keys(self):
        result = self._call()
        for key in ("alert_type", "severity", "camera_id", "dedup_key", "person_name"):
            assert key in result, f"Missing key: {key}"

    def test_alert_type_matches_input(self):
        result = self._call()
        assert result["alert_type"] == "UNKNOWN_PERSON"

    def test_severity_matches_input(self):
        result = self._call()
        assert result["severity"] == "MEDIUM"

    def test_invalid_camera_id_returns_empty_dict(self):
        from backend.app.db.session import upsert_security_alert
        result = upsert_security_alert(
            alert_type="TEST",
            severity="LOW",
            camera_id="not-a-uuid",
            camera_location="Loc",
            person_name="X",
            dedup_key="key",
        )
        assert result == {}


# ---------------------------------------------------------------------------
# log_detection_event — invalid camera_id silently skipped
# ---------------------------------------------------------------------------

class TestLogDetectionEvent:
    def test_invalid_camera_id_does_not_raise(self):
        from backend.app.db.session import log_detection_event
        # Must not raise; returns None
        result = log_detection_event(
            camera_id="not-a-uuid",
            camera_location="Gate",
            event_type="UNKNOWN",
            person_name="X",
            similarity=0.0,
        )
        assert result is None

    def test_valid_camera_id_calls_db(self):
        from backend.app.db.session import log_detection_event

        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)
        mock_db.execute.return_value = MagicMock()

        with patch("backend.app.db.session.SessionLocal", return_value=mock_db):
            log_detection_event(
                camera_id="00000000-0000-0000-0000-000000000002",
                camera_location="Corridor",
                event_type="STUDENT",
                person_name="Alice",
                similarity=0.95,
            )
        mock_db.execute.assert_called_once()
        params = mock_db.execute.call_args.args[1]
        assert params["event_type"] == "RECOGNIZED"


# ---------------------------------------------------------------------------
# get_security_summary — returns {} on DB error
# ---------------------------------------------------------------------------

class TestGetSecuritySummary:
    def test_returns_empty_dict_on_db_error(self):
        from backend.app.db.session import get_security_summary

        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)
        mock_db.execute.side_effect = Exception("DB unavailable")

        with patch("backend.app.db.session.SessionLocal", return_value=mock_db):
            result = get_security_summary()
        assert result == {}

    def test_returns_dict_on_success(self):
        from backend.app.db.session import get_security_summary

        fake_row = SimpleNamespace(
            _mapping={
                "active_alerts": 2,
                "acknowledged_alerts": 1,
                "active_blacklist": 0,
                "events_last_hour": 5,
                "unknown_today": 3,
                "blacklisted_today": 0,
            }
        )
        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)
        mock_db.execute.return_value.fetchone.return_value = fake_row

        with patch("backend.app.db.session.SessionLocal", return_value=mock_db):
            result = get_security_summary()
        assert result["active_alerts"] == 2
        assert result["unknown_today"] == 3


# ---------------------------------------------------------------------------
# SecurityService thin-delegation
# ---------------------------------------------------------------------------

from backend.app.services.security_service import SecurityService


class TestSecurityServiceDelegation:
    def test_get_all_alerts_delegates(self):
        with patch("backend.app.services.security_service.get_alerts", return_value=[]) as m:
            SecurityService.get_all_alerts(status="NEW", severity="HIGH")
            m.assert_called_once_with(status="NEW", severity="HIGH")

    def test_acknowledge_delegates(self):
        aid = str(uuid.uuid4())
        with patch("backend.app.services.security_service.acknowledge_alert", return_value=None) as m:
            SecurityService.acknowledge(aid)
            m.assert_called_once_with(aid)

    def test_resolve_delegates(self):
        aid = str(uuid.uuid4())
        with patch("backend.app.services.security_service.resolve_alert", return_value=None) as m:
            SecurityService.resolve(aid, "Cleared")
            m.assert_called_once_with(aid, "Cleared")

    def test_get_blacklist_entries_delegates(self):
        with patch("backend.app.services.security_service.get_blacklist", return_value=[]) as m:
            SecurityService.get_blacklist_entries(status="ACTIVE")
            m.assert_called_once_with(status="ACTIVE")

    def test_add_to_blacklist_delegates(self):
        with patch("backend.app.services.security_service.add_blacklist_entry", return_value={}) as m:
            SecurityService.add_to_blacklist("Eve", "Trespass", severity="HIGH", notes="Note")
            m.assert_called_once_with(full_name="Eve", reason="Trespass", severity="HIGH", notes="Note")

    def test_deactivate_blacklist_delegates(self):
        eid = str(uuid.uuid4())
        with patch("backend.app.services.security_service.deactivate_blacklist_entry", return_value=True) as m:
            result = SecurityService.deactivate_blacklist(eid)
            m.assert_called_once_with(eid)
            assert result is True

    def test_get_recent_events_delegates(self):
        with patch("backend.app.services.security_service.get_recent_detection_events", return_value=[]) as m:
            SecurityService.get_recent_events(limit=10)
            m.assert_called_once_with(10)

    def test_get_summary_delegates(self):
        with patch("backend.app.services.security_service.get_security_summary", return_value={}) as m:
            SecurityService.get_summary()
            m.assert_called_once()


# ---------------------------------------------------------------------------
# SecurityService.get_person_tracking_history — DB error returns []
# ---------------------------------------------------------------------------

class TestGetPersonTrackingHistory:
    def test_returns_empty_list_on_db_error(self):
        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)
        mock_db.execute.side_effect = Exception("connection refused")

        with patch("backend.app.db.session.SessionLocal", return_value=mock_db):
            result = SecurityService.get_person_tracking_history("Alice")
        assert result == []

    def test_returns_rows_mapped_to_dicts(self):
        fake_row = MagicMock()
        fake_row._mapping = {
            "camera_id": "cam-01",
            "event_type": "STUDENT",
            "track_id": "trk-001",
            "first_seen": datetime(2024, 1, 1, tzinfo=timezone.utc),
            "last_seen": datetime(2024, 1, 1, 1, tzinfo=timezone.utc),
            "sighting_count": 3,
        }
        mock_db = MagicMock()
        mock_db.__enter__ = MagicMock(return_value=mock_db)
        mock_db.__exit__ = MagicMock(return_value=False)
        mock_db.execute.return_value.fetchall.return_value = [fake_row]

        with patch("backend.app.db.session.SessionLocal", return_value=mock_db):
            result = SecurityService.get_person_tracking_history("trk-001")
        assert len(result) == 1
        assert result[0]["camera_id"] == "cam-01"
        assert result[0]["sighting_count"] == 3


# ---------------------------------------------------------------------------
# SecurityService.on_student_observed — no-op hook
# ---------------------------------------------------------------------------

class TestOnStudentObserved:
    def test_callable_without_error(self):
        SecurityService.on_student_observed(
            person_id=str(uuid.uuid4()),
            person_name="Alice",
            camera_id="cam-01",
            timestamp="2024-01-01T00:00:00Z",
        )

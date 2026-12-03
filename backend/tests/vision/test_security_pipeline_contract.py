"""
Contract test: SecurityVisionPipeline → InsightFace ArcFace + pgvector pipeline.

Verifies that:
  1. process_frame() does not use the legacy histogram FaceRecognizer.
  2. embed_face() is called once per detected face with (frame, face, registry).
  3. _search() receives a 512-d L2-normalized float32 vector.
  4. [x1, y1, x2, y2] bboxes from detect_faces() are converted to (x, y, w, h)
     before tracker.update(), yielding accurate SecurityTrack centroids.
  5. Detection dicts passed to tracker.update() contain the required keys.
  6. process_frame() returns (annotated_frame: ndarray, events: list).

No real camera, real model, or live database connection is used.
"""
from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import numpy as np


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_fake_detected_face(x1=50, y1=50, x2=200, y2=200, score=0.9):
    from backend.app.vision.detector import DetectedFace

    return DetectedFace(
        bbox=[x1, y1, x2, y2],
        landmarks=None,
        det_score=score,
        _raw=None,
    )


def _blank_frame(h=480, w=640):
    return np.zeros((h, w, 3), dtype=np.uint8)


def _make_embedding_result(seed: int = 1):
    from backend.app.vision.embedder import EMBEDDING_DIM, EmbeddingResult

    rng = np.random.default_rng(seed)
    vec = rng.standard_normal(EMBEDDING_DIM).astype(np.float32)
    vec = (vec / np.linalg.norm(vec)).astype(np.float32)
    return EmbeddingResult(vector=vec, det_score=0.9, quality_score=0.8)


# ---------------------------------------------------------------------------
# Contract tests
# ---------------------------------------------------------------------------

class TestSecurityPipelineArcFaceContract:
    """Contract tests for the ArcFace + pgvector SecurityVisionPipeline."""

    def _make_pipeline(self):
        from backend.app.vision.pipeline import SecurityVisionPipeline

        dummy_session_factory = MagicMock()
        return SecurityVisionPipeline(db_session_factory=dummy_session_factory)

    def _run_pipeline(self, fake_faces, search_results=None, frame=None):
        frame = frame if frame is not None else _blank_frame()
        pipeline = self._make_pipeline()

        embed_calls = []
        search_vectors = []

        def fake_embed(frm, face, registry=None):
            embed_calls.append((frm, face, registry))
            return _make_embedding_result(seed=len(embed_calls))

        def fake_search(vec):
            search_vectors.append(vec)
            return list(search_results or [])

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=fake_faces),
            patch("backend.app.vision.pipeline.embed_face", side_effect=fake_embed),
            patch.object(pipeline, "_search", side_effect=fake_search),
            patch.object(pipeline.tracker, "update", return_value=[]),
            patch("backend.app.vision.pipeline.log_detection_event"),
            patch("backend.app.vision.pipeline.upsert_security_alert", return_value={}),
        ):
            annotated, events = pipeline.process_frame(frame)

        return pipeline, embed_calls, search_vectors, annotated, events

    def test_no_legacy_recognizer_attribute(self):
        pipeline = self._make_pipeline()
        assert not hasattr(pipeline, "recognizer")

    def test_no_faces_skips_embed_and_search(self):
        _, embed_calls, search_vectors, annotated, events = self._run_pipeline(fake_faces=[])
        assert embed_calls == []
        assert search_vectors == []
        assert isinstance(annotated, np.ndarray)
        assert events == []

    def test_empty_frame_returns_cleanly(self):
        pipeline = self._make_pipeline()
        empty = np.zeros((0, 0, 3), dtype=np.uint8)
        res_frame, events = pipeline.process_frame(empty)
        assert res_frame is empty
        assert events == []

    def test_embed_called_once_per_face_with_frame_and_detected_face(self):
        faces = [
            _make_fake_detected_face(50, 50, 200, 200),
            _make_fake_detected_face(300, 60, 460, 220),
        ]
        pipeline, embed_calls, search_vectors, _, _ = self._run_pipeline(fake_faces=faces)
        assert len(embed_calls) == 2
        assert len(search_vectors) == 2
        for call_idx, (frm, face_arg, reg_arg) in enumerate(embed_calls):
            assert isinstance(frm, np.ndarray)
            assert face_arg is faces[call_idx]
            assert reg_arg is pipeline.registry

    def test_search_receives_512d_unit_vector(self):
        faces = [_make_fake_detected_face()]
        _, _, search_vectors, _, _ = self._run_pipeline(fake_faces=faces)
        assert len(search_vectors) == 1
        vec = search_vectors[0]
        assert vec.shape == (512,)
        assert vec.dtype == np.float32
        assert abs(float(np.linalg.norm(vec)) - 1.0) < 1e-3

    def test_detection_dict_has_required_keys_and_xywh_bbox(self):
        required_keys = {"bbox", "kind", "person_id", "person_name", "similarity", "is_suspicious"}
        faces = [_make_fake_detected_face(100, 80, 240, 260)]
        pipeline = self._make_pipeline()
        captured_detections = []

        def fake_tracker_update(dets):
            captured_detections.extend(dets)
            return []

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=faces),
            patch("backend.app.vision.pipeline.embed_face", return_value=_make_embedding_result()),
            patch.object(pipeline, "_search", return_value=[]),
            patch.object(pipeline.tracker, "update", side_effect=fake_tracker_update),
            patch("backend.app.vision.pipeline.log_detection_event"),
        ):
            pipeline.process_frame(_blank_frame())

        assert len(captured_detections) == 1
        det = captured_detections[0]
        missing = required_keys - set(det.keys())
        assert not missing, f"Detection dict missing keys: {missing}"
        # [100, 80, 240, 260] -> (x=100, y=80, w=140, h=180)
        assert det["bbox"] == (100, 80, 140, 180)

    def test_tracker_centroid_matches_face_center(self):
        faces = [_make_fake_detected_face(100, 100, 200, 220)]
        pipeline = self._make_pipeline()

        with (
            patch("backend.app.vision.pipeline.detect_faces", return_value=faces),
            patch("backend.app.vision.pipeline.embed_face", return_value=_make_embedding_result()),
            patch.object(pipeline, "_search", return_value=[]),
            patch("backend.app.vision.pipeline.log_detection_event"),
            patch("backend.app.vision.pipeline.upsert_security_alert", return_value={"alert_type": "UNKNOWN_PERSON"}),
        ):
            pipeline.process_frame(_blank_frame())

        tracks = list(pipeline.tracker.tracks.values())
        assert len(tracks) == 1
        assert tracks[0].bbox == (100, 100, 100, 120)
        assert tracks[0].centroid == (150.0, 160.0)

    def test_process_frame_returns_annotated_and_events(self):
        faces = [_make_fake_detected_face()]
        _, _, _, annotated, events = self._run_pipeline(
            fake_faces=faces,
            search_results=[(uuid.uuid4(), None, 0.25)],
        )
        assert isinstance(annotated, np.ndarray)
        assert annotated.shape == (480, 640, 3)
        assert isinstance(events, list)

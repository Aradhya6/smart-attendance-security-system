"""
Vision pipelines for Smart Attendance and Campus Security.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from backend.app.vision.detector import detect_faces
from backend.app.vision.embedder import embed_face
from backend.app.vision.recognizer import (
    FaceResult,
    IdentityCandidate,
    aggregate_candidates,
    decide,
)
from backend.app.vision.tracker import SecurityTracker
from backend.app.core.config import settings
from backend.app.db.session import (
    log_detection_event,
    upsert_security_alert,
)

logger = logging.getLogger(__name__)

# ============================================================
# ATTENDANCE PIPELINE
# Detect -> Embed -> pgvector search -> Decide -> FaceResult
# ============================================================

class VisionPipeline:
    """Attendance recognition pipeline."""

    def __init__(
        self,
        db_session_factory=None,
        threshold: float = 0.50,
        margin: float = 0.05,
        top_k: int = 5,
        registry=None,
        student_id_cache: Optional[Dict[uuid.UUID, tuple]] = None,
    ) -> None:
        self.db_session_factory = db_session_factory
        self.threshold = threshold
        self.margin = margin
        self.top_k = top_k
        self.registry = registry
        self.student_id_cache: Dict[uuid.UUID, tuple] = (
            student_id_cache or {}
        )

    def process(self, frame: np.ndarray) -> List[FaceResult]:
        """Run attendance recognition on one frame."""

        detected = detect_faces(frame, registry=self.registry)

        if not detected:
            return []

        results: List[FaceResult] = []

        for face in detected:
            emb_result = embed_face(
                frame,
                face,
                registry=self.registry,
            )

            if emb_result is None:
                results.append(
                    FaceResult(
                        recognized=False,
                        kind="UNKNOWN",
                        student_id=None,
                        name=None,
                        similarity=0.0,
                        bbox=face.bbox,
                        det_score=face.det_score,
                    )
                )
                continue

            raw_candidates = self._search(emb_result.vector)
            candidates = aggregate_candidates(raw_candidates)

            recognized, kind, best = decide(
                candidates,
                self.threshold,
                self.margin,
            )

            if recognized and best is not None:
                student_uuid = best.student_id
                sid_str, name = self._lookup(student_uuid)

                results.append(
                    FaceResult(
                        recognized=True,
                        kind=kind,
                        student_id=sid_str,
                        name=name,
                        similarity=best.similarity,
                        bbox=face.bbox,
                        det_score=face.det_score,
                        _student_uuid=student_uuid,
                    )
                )
            else:
                results.append(
                    FaceResult(
                        recognized=False,
                        kind="UNKNOWN",
                        student_id=None,
                        name=None,
                        similarity=best.similarity if best else 0.0,
                        bbox=face.bbox,
                        det_score=face.det_score,
                    )
                )

        return results

    def _search(self, vector: np.ndarray):
        """Search registered face embeddings in the database."""

        if self.db_session_factory is None:
            return []

        try:
            from backend.app.db.repositories.face_repo import nearest

            with self.db_session_factory() as db:
                return nearest(db, vector, k=self.top_k)

        except Exception as exc:
            logger.warning("VisionPipeline._search error: %s", exc)
            return []

    def _lookup(
        self,
        student_uuid: Optional[uuid.UUID],
    ) -> tuple:
        """Resolve an internal UUID to a student ID and name."""

        if student_uuid is None:
            return None, None

        entry = self.student_id_cache.get(student_uuid)

        if entry:
            return entry

        return str(student_uuid)[:8], None

    def update_cache(
        self,
        student_uuid: uuid.UUID,
        student_id_str: str,
        name: str,
    ) -> None:
        self.student_id_cache[student_uuid] = (
            student_id_str,
            name,
        )


# ============================================================
# SECURITY PIPELINE
# ============================================================

COLOR_GREEN = (0, 200, 0)
COLOR_RED = (0, 0, 255)
COLOR_CRITICAL = (0, 0, 180)


class SecurityVisionPipeline:
    """Security monitoring pipeline using ArcFace and pgvector."""

    def __init__(
        self,
        db_session_factory=None,
        threshold: float = settings.recognition_threshold,
        margin: float = settings.recognition_margin,
        top_k: int = settings.top_k,
        registry=None,
        name_cache_ttl_seconds: float = 60.0,
    ) -> None:
        if db_session_factory is None:
            from backend.app.db.session import SessionLocal
            db_session_factory = SessionLocal

        self.db_session_factory = db_session_factory
        self.threshold = threshold
        self.margin = margin
        self.top_k = top_k
        self.registry = registry
        self.tracker = SecurityTracker()
        self.last_alert_time: Dict[str, float] = {}
        self.last_event_time: Dict[str, float] = {}
        self.last_detections: List[Dict[str, Any]] = []
        self._name_cache: Dict[uuid.UUID, Tuple[Optional[str], Optional[str], float]] = {}
        self._name_cache_ttl_seconds = name_cache_ttl_seconds

    @staticmethod
    def _to_xywh(bbox: List[int]) -> Tuple[int, int, int, int]:
        """Convert [x1, y1, x2, y2] corner coordinates to (x, y, w, h)."""
        x1, y1, x2, y2 = [int(v) for v in bbox]
        return (x1, y1, max(0, x2 - x1), max(0, y2 - y1))

    @staticmethod
    def _unknown_detection(
        bbox_xywh: Tuple[int, int, int, int],
        similarity: float = 0.0,
    ) -> Dict[str, Any]:
        return {
            "bbox": bbox_xywh,
            "kind": "UNKNOWN",
            "person_id": None,
            "person_name": "Unknown Person",
            "similarity": similarity,
            "is_suspicious": True,
            "student_uuid": None,
            "blacklist_entry_id": None,
        }

    def process_frame(
        self,
        frame: np.ndarray,
        camera_id: str = settings.default_camera_id,
        camera_location: str = settings.default_camera_location,
        db=None,
    ) -> Tuple[np.ndarray, List[Dict[str, Any]]]:

        self.last_detections = []
        if frame is None or frame.size == 0:
            return frame, []

        annotated = frame.copy()
        height, width = annotated.shape[:2]

        # 1. Detect faces once using shared SCRFD detector.
        detected_faces = detect_faces(
            frame, registry=self.registry
        )

        detections: List[Dict[str, Any]] = []

        # 2. Generate ArcFace embeddings and search pgvector.
        for face in detected_faces:
            bbox_xywh = self._to_xywh(face.bbox)
            emb_result = embed_face(
                frame, face, registry=self.registry
            )

            if emb_result is None:
                detections.append(self._unknown_detection(bbox_xywh, 0.0))
                continue

            raw_candidates = (
                self._search(emb_result.vector, db=db)
                if db is not None
                else self._search(emb_result.vector)
            )
            candidates = aggregate_candidates(raw_candidates)

            recognized, kind, best = decide(
                candidates,
                self.threshold,
                self.margin,
            )

            if recognized and best is not None:
                person_id, person_name = (
                    self._lookup(best, db=db)
                    if db is not None
                    else self._lookup(best)
                )
                if person_id is None and person_name is None:
                    # Inactive / missing identity record is treated as UNKNOWN.
                    detections.append(self._unknown_detection(bbox_xywh, 0.0))
                    continue

                detections.append({
                    "bbox": bbox_xywh,
                    "kind": kind,
                    "person_id": person_id,
                    "person_name": person_name or "Unknown Person",
                    "similarity": best.similarity,
                    "is_suspicious": kind in ("UNKNOWN", "BLACKLISTED"),
                    "student_uuid": best.student_id,
                    "blacklist_entry_id": best.blacklist_entry_id,
                })
            else:
                detections.append(
                    self._unknown_detection(
                        bbox_xywh,
                        best.similarity if best else 0.0,
                    )
                )

        self.last_detections = list(detections)

        # 3. Update security tracks.
        tracks = self.tracker.update(detections)

        events_generated: List[Dict[str, Any]] = []
        now_ts = time.time()

        # 4. Generate detection events and alerts.
        for track in tracks:
            x, y, bw, bh = track.bbox
            kind = track.kind
            name = track.person_name
            x1 = max(0, int(x))
            y1 = max(0, int(y))
            x2 = min(width, int(x + bw))
            y2 = min(height, int(y + bh))

            # Map STUDENT -> RECOGNIZED to match chk_detection_events_type.
            db_event_type = "RECOGNIZED" if kind == "STUDENT" else kind
            event_cooldown = (
                settings.unknown_event_cooldown_seconds
                if kind == "UNKNOWN"
                else settings.recognized_event_cooldown_seconds
            )
            event_key = f"{db_event_type}:{camera_id}:{track.track_id}"
            last_event_ts = self.last_event_time.get(event_key, 0.0)
            if now_ts - last_event_ts >= event_cooldown:
                self.last_event_time[event_key] = now_ts
                event_kwargs = dict(
                    camera_id=camera_id,
                    camera_location=camera_location,
                    event_type=db_event_type,
                    person_name=name,
                    similarity=track.similarity,
                    student_id=track.student_uuid,
                    blacklist_entry_id=track.blacklist_entry_id,
                    track_id=track.track_id,
                    bbox=[x1, y1, x2, y2],
                )
                if db is not None:
                    event_kwargs["db"] = db
                log_detection_event(**event_kwargs)

            if kind in ("UNKNOWN", "BLACKLISTED"):
                alert_type = (
                    "BLACKLISTED_PERSON"
                    if kind == "BLACKLISTED"
                    else "UNKNOWN_PERSON"
                )

                severity = (
                    "CRITICAL"
                    if kind == "BLACKLISTED"
                    else "MEDIUM"
                )

                dedup_key = f"{alert_type}:{camera_id}:{name}"[:128]

                last_time = self.last_alert_time.get(
                    dedup_key, 0.0
                )

                if now_ts - last_time >= settings.alert_dedup_window_seconds:
                    self.last_alert_time[dedup_key] = now_ts

                    alert_kwargs = dict(
                        alert_type=alert_type,
                        severity=severity,
                        camera_id=camera_id,
                        camera_location=camera_location,
                        person_name=name,
                        dedup_key=dedup_key,
                        window_seconds=settings.alert_dedup_window_seconds,
                        similarity=track.similarity,
                        blacklist_entry_id=track.blacklist_entry_id,
                        student_id=track.student_uuid,
                    )
                    if db is not None:
                        alert_kwargs["db"] = db
                    alert = upsert_security_alert(**alert_kwargs)

                    events_generated.append(alert)

            # 5. Annotate frame.
            if kind == "STUDENT":
                color = COLOR_GREEN
                label = f"{name} (KNOWN)"
                thickness = 2
            elif kind == "BLACKLISTED":
                color = COLOR_CRITICAL
                label = f"BLACKLISTED: {name}"
                thickness = 3
            else:
                color = COLOR_RED
                label = "UNKNOWN PERSON"
                thickness = 2

            cv2.rectangle(
                annotated,
                (x1, y1),
                (x2, y2),
                color,
                thickness,
            )

            label_size, _ = cv2.getTextSize(
                label,
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                2,
            )

            cv2.rectangle(
                annotated,
                (x1, max(0, y1 - label_size[1] - 8)),
                (x1 + label_size[0] + 6, y1),
                color,
                -1,
            )

            cv2.putText(
                annotated,
                label,
                (x1 + 3, max(12, y1 - 5)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )

        # 6. Camera telemetry.
        header = (
            f"CAM: {camera_id} | {camera_location} | "
            f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        cv2.rectangle(
            annotated, (0, 0), (width, 28), (20, 20, 20), -1
        )

        cv2.putText(
            annotated,
            header,
            (10, 19),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (220, 220, 220),
            1,
        )

        return annotated, events_generated

    # --------------------------------------------------------
    # Database helpers
    # --------------------------------------------------------

    def _search(self, vector: np.ndarray, db=None):
        if db is not None:
            try:
                from backend.app.db.repositories.face_repo import nearest
                return nearest(db, vector, k=self.top_k)
            except Exception as exc:
                logger.warning("SecurityVisionPipeline._search error: %s", exc)
                return []

        if self.db_session_factory is None:
            return []

        try:
            from backend.app.db.repositories.face_repo import nearest

            with self.db_session_factory() as session:
                return nearest(session, vector, k=self.top_k)
        except Exception as exc:
            logger.warning(
                "SecurityVisionPipeline._search error: %s", exc
            )
            return []

    def _lookup(
        self,
        candidate: IdentityCandidate,
        db=None,
    ) -> Tuple[Optional[str], Optional[str]]:

        if candidate.blacklist_entry_id is not None:
            key = candidate.blacklist_entry_id
        elif candidate.student_id is not None:
            key = candidate.student_id
        else:
            return None, None

        now_ts = time.time()
        cached = self._name_cache.get(key)
        if cached is not None:
            cached_pid, cached_name, expires_at = cached
            if now_ts < expires_at:
                return cached_pid, cached_name
            self._name_cache.pop(key, None)

        if db is None and self.db_session_factory is None:
            return str(key)[:8], None

        def _query(session) -> Optional[Tuple[Optional[str], Optional[str]]]:
            if candidate.blacklist_entry_id is not None:
                from backend.app.models.blacklist import BlacklistEntry

                entry = session.get(BlacklistEntry, key)

                if entry is not None:
                    if getattr(entry, "status", None) == "INACTIVE":
                        self._name_cache.pop(key, None)
                        return None, None
                    result = (str(key), entry.full_name)
                    self._name_cache[key] = (*result, now_ts + self._name_cache_ttl_seconds)
                    return result
            else:
                from backend.app.models.student import Student

                student = session.get(Student, key)

                if student is not None:
                    if getattr(student, "status", None) == "INACTIVE":
                        self._name_cache.pop(key, None)
                        return None, None
                    result = (student.student_id, student.name)
                    self._name_cache[key] = (*result, now_ts + self._name_cache_ttl_seconds)
                    return result
            return None

        try:
            if db is not None:
                found = _query(db)
                if found is not None:
                    return found
            else:
                with self.db_session_factory() as session:
                    found = _query(session)
                    if found is not None:
                        return found
        except Exception as exc:
            logger.warning(
                "SecurityVisionPipeline._lookup error: %s", exc
            )

        return str(key)[:8], None


# Existing security-module imports expect this object.
vision_pipeline = SecurityVisionPipeline()
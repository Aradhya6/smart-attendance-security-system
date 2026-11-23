
"""Vision pipelines for Smart Attendance and Campus Security."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from backend.app.vision.detector import (
    detect_faces,
    FaceDetector,
)
from backend.app.vision.embedder import embed_face
from backend.app.vision.recognizer import (
    FaceResult,
    FaceRecognizer,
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
# Detect -> Identify -> Track -> Log -> Alert -> Annotate
# ============================================================

COLOR_GREEN = (0, 200, 0)
COLOR_RED = (0, 0, 255)
COLOR_CRITICAL = (0, 0, 180)


class SecurityVisionPipeline:
    """Security monitoring pipeline for camera frames."""

    def __init__(self):
        self.detector = FaceDetector()
        self.recognizer = FaceRecognizer()
        self.tracker = SecurityTracker()
        self.last_alert_time: Dict[str, float] = {}

    def process_frame(
        self,
        frame: np.ndarray,
        camera_id: str = settings.DEFAULT_CAMERA_ID,
        camera_location: str = settings.DEFAULT_CAMERA_LOCATION,
    ) -> Tuple[np.ndarray, List[Dict[str, Any]]]:

        if frame is None or frame.size == 0:
            return frame, []

        annotated = frame.copy()
        height, width = annotated.shape[:2]

        # 1. Detect faces.
        bboxes = self.detector.detect_faces(frame)

        # 2. Identify each face.
        detections: List[Dict[str, Any]] = []

        for bbox in bboxes:
            chip = self.detector.extract_face_chip(frame, bbox)
            ident = self.recognizer.identify(chip)

            detections.append(
                {
                    "bbox": bbox,
                    "kind": ident["kind"],
                    "person_id": ident.get("person_id"),
                    "person_name": ident["person_name"],
                    "similarity": ident["similarity"],
                    "is_suspicious": ident["is_suspicious"],
                }
            )

        # 3. Update security tracks.
        tracks = self.tracker.update(detections)

        events_generated: List[Dict[str, Any]] = []
        now_ts = time.time()

        # 4. Process tracks and generate alerts.
        for track in tracks:
            x, y, bw, bh = track.bbox
            kind = track.kind
            name = track.person_name

            log_detection_event(
                camera_id=camera_id,
                camera_location=camera_location,
                event_type=kind,
                person_name=name,
                similarity=track.similarity,
            )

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

                dedup_key = f"{alert_type}:{camera_id}:{name}"

                last_time = self.last_alert_time.get(
                    dedup_key,
                    0.0,
                )

                if now_ts - last_time >= 10.0:
                    self.last_alert_time[dedup_key] = now_ts

                    alert = upsert_security_alert(
                        alert_type=alert_type,
                        severity=severity,
                        camera_id=camera_id,
                        camera_location=camera_location,
                        person_name=name,
                        dedup_key=dedup_key,
                        window_seconds=settings.ALERT_DEDUP_WINDOW_SECONDS,
                    )

                    events_generated.append(alert)

            # 5. Draw bounding boxes and labels.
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
                (x, y),
                (x + bw, y + bh),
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
                (x, max(0, y - label_size[1] - 8)),
                (x + label_size[0] + 6, y),
                color,
                -1,
            )

            cv2.putText(
                annotated,
                label,
                (x + 3, max(12, y - 5)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )

        # 6. Camera telemetry header.
        header = (
            f"CAM: {camera_id} | {camera_location} | "
            f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        cv2.rectangle(
            annotated,
            (0, 0),
            (width, 28),
            (20, 20, 20),
            -1,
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


# Existing security-module imports expect this object.
vision_pipeline = SecurityVisionPipeline()

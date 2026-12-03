"""
CameraManager — Phase 14.

Single-camera manager for the MVP. Manages worker lifecycle and the
student-label cache for the shared VisionPipeline.
"""
from __future__ import annotations

import logging
import uuid
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class CameraManager:
    def __init__(self) -> None:
        self._workers: Dict[uuid.UUID, object] = {}  # camera_id → CameraWorker

    def start_worker(
        self,
        camera_id: uuid.UUID,
        db: Session,
        session_label: Optional[str] = None,
        mode: str = "attendance",
        require_timetable: bool = False,
    ) -> str:
        """Start a worker for the given camera in 'attendance' or 'security' mode."""
        from backend.app.cameras.webcam import WebcamSource
        from backend.app.cameras.worker import CameraWorker, RUNNING
        from backend.app.core.config import get_settings
        from backend.app.models.camera import Camera
        from backend.app.models.student import Student
        from backend.app.vision.model_registry import ModelRegistry
        from backend.app.vision.pipeline import SecurityVisionPipeline, VisionPipeline
        from backend.app.api.v1.stream import get_preview_webcam

        mode = (mode or "attendance").strip().lower()
        if mode not in ("attendance", "security"):
            raise ValueError(f"Unsupported worker mode: {mode}")

        if camera_id in self._workers:
            w = self._workers[camera_id]
            if w.status == RUNNING:
                raise ValueError(f"Worker for camera {camera_id} is already running")

        settings = get_settings()

        # Load camera record
        camera = db.get(Camera, camera_id)
        if camera is None:
            raise ValueError(f"Camera {camera_id} not found")

        registry = ModelRegistry.instance()
        from backend.app.db.session import SessionLocal

        if mode == "security":
            pipeline = SecurityVisionPipeline(
                db_session_factory=SessionLocal,
                threshold=settings.recognition_threshold,
                margin=settings.recognition_margin,
                top_k=settings.top_k,
                registry=registry,
            )
        else:
            # Build student label cache using actual Student model attributes (status, name)
            students = db.query(Student).filter(Student.status == "ACTIVE").all()
            student_cache = {s.id: (s.student_id, s.name) for s in students}
            pipeline = VisionPipeline(
                db_session_factory=SessionLocal,
                threshold=settings.recognition_threshold,
                margin=settings.recognition_margin,
                top_k=settings.top_k,
                registry=registry,
                student_id_cache=student_cache,
            )

        # Source
        try:
            cam_index = int(camera.source_url or settings.webcam_index)
        except (ValueError, TypeError):
            cam_index = int(settings.webcam_index)

        # Release any preview camera if holding index 0 (Windows camera exclusivity)
        try:
            preview_cam = get_preview_webcam(cam_index)
            if preview_cam.is_open():
                preview_cam.release()
        except Exception as exc:
            logger.debug("Error releasing preview camera: %s", exc)

        source = WebcamSource(camera_index=cam_index)

        worker = CameraWorker(
            camera_id=camera_id,
            source=source,
            pipeline=pipeline,
            mode=mode,
            camera_location=camera.location,
        )

        if mode == "attendance":
            # Resolve active lecture from timetable if available
            from backend.app.services.attendance_service import AttendanceService
            from backend.app.services.timetable_service import TimetableService

            active_lecture = TimetableService(db).resolve_active_lecture(camera_id=camera_id)
            if require_timetable and active_lecture is None:
                raise ValueError("No active lecture found in the timetable for this camera and time.")

            if active_lecture is not None:
                att_service = AttendanceService(
                    session_label=active_lecture.session_label,
                    lecture_session_id=active_lecture.id,
                    timetable_entry_id=active_lecture.timetable_entry_id,
                    subject_id=active_lecture.subject_id,
                    conducted_by_faculty_id=active_lecture.actual_faculty_id,
                    require_timetable=True,
                )
            else:
                att_service = AttendanceService(
                    session_label=session_label,
                    require_timetable=require_timetable,
                )
            worker.add_observer(att_service.handle_confirmed)

            # Wire detection event handler (Phase 17)
            from backend.app.services.detection_service import DetectionService
            det_service = DetectionService()
            worker.add_observer(det_service.handle_observation)

        worker.start()
        self._workers[camera_id] = worker
        logger.info(
            "CameraManager: started %s worker for camera %s (location=%s, session=%s)",
            mode,
            camera_id,
            camera.location,
            session_label or "DEFAULT",
        )
        return worker.status

    def stop_worker(self, camera_id: uuid.UUID) -> str:
        """Stop a worker. Returns final status."""
        from backend.app.cameras.worker import STOPPED
        if camera_id not in self._workers:
            return STOPPED
        worker = self._workers.pop(camera_id)
        worker.stop()
        return STOPPED

    def list_workers(self) -> List[dict]:
        return [
            {
                "camera_id": str(cid),
                "status": w.status,
                "fps": round(w.fps, 1),
                "last_error": w.last_error,
                "mode": getattr(w, "mode", "attendance"),
            }
            for cid, w in self._workers.items()
        ]

    def get_worker(self, camera_id: uuid.UUID):
        return self._workers.get(camera_id)

    def stop_all(self) -> None:
        for camera_id in list(self._workers.keys()):
            try:
                self.stop_worker(camera_id)
            except Exception as exc:
                logger.warning("Error stopping worker %s: %s", camera_id, exc)


# Module-level singleton
camera_manager = CameraManager()

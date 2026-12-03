import logging
import uuid
from typing import List, Dict, Any, Optional
from sqlalchemy import text
from sqlalchemy.orm import Session
from ..db.session import (
    get_alerts,
    acknowledge_alert,
    resolve_alert,
    get_blacklist,
    add_blacklist_entry,
    deactivate_blacklist_entry,
    get_recent_detection_events,
    get_security_summary,
)

logger = logging.getLogger("security_service")


class BlacklistEnrollmentError(ValueError):
    """Structured error raised during blacklist photo enrollment."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class SecurityService:
    @staticmethod
    def get_all_alerts(
        status: Optional[str] = None,
        severity: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        if db is not None:
            return get_alerts(status=status, severity=severity, db=db)
        return get_alerts(status=status, severity=severity)

    @staticmethod
    def acknowledge(alert_id: str, db: Optional[Session] = None) -> Optional[Dict[str, Any]]:
        if db is not None:
            return acknowledge_alert(alert_id, db=db)
        return acknowledge_alert(alert_id)

    @staticmethod
    def resolve(alert_id: str, note: str, db: Optional[Session] = None) -> Optional[Dict[str, Any]]:
        if db is not None:
            return resolve_alert(alert_id, note, db=db)
        return resolve_alert(alert_id, note)

    @staticmethod
    def get_blacklist_entries(
        status: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        entries = get_blacklist(status=status, db=db) if db is not None else get_blacklist(status=status)
        if not entries or db is None:
            return entries
        try:
            rows = db.execute(
                text(
                    """
                    SELECT blacklist_entry_id::text AS bid, COUNT(*) AS cnt
                    FROM face_embeddings
                    WHERE blacklist_entry_id IS NOT NULL AND is_active = true
                    GROUP BY blacklist_entry_id
                    """
                )
            ).fetchall()
            counts = {r.bid: int(r.cnt) for r in rows}
            for entry in entries:
                cnt = counts.get(entry["id"], 0)
                entry["embedding_count"] = cnt
                entry["has_face_embedding"] = cnt > 0
        except Exception as exc:
            logger.debug("Could not enrich blacklist embedding counts: %s", exc)
        return entries

    @staticmethod
    def add_to_blacklist(
        full_name: str,
        reason: str,
        severity: str = "CRITICAL",
        notes: Optional[str] = None,
        category: Optional[str] = None,
        created_by: Optional[uuid.UUID] = None,
        db: Optional[Session] = None,
    ) -> Dict[str, Any]:
        if db is not None:
            return add_blacklist_entry(
                full_name=full_name,
                reason=reason,
                severity=severity,
                notes=notes,
                category=category,
                created_by=created_by,
                db=db,
            )
        return add_blacklist_entry(full_name=full_name, reason=reason, severity=severity, notes=notes)

    @staticmethod
    def enroll_blacklist_with_photo(
        full_name: str,
        reason: str,
        raw_bytes: bytes,
        content_type: Optional[str] = None,
        severity: str = "CRITICAL",
        category: Optional[str] = None,
        notes: Optional[str] = None,
        actor_user_id: Optional[uuid.UUID] = None,
        client_ip: str = "unknown",
        db: Optional[Session] = None,
    ) -> Dict[str, Any]:
        """
        Enroll a blacklist person from an uploaded photograph:
        validate metadata & image -> quality check -> single face detection ->
        512-d L2-normalized ArcFace embedding -> duplicate check -> persist entry + embedding.
        """
        from backend.app.core.config import get_settings
        from backend.app.db.repositories import face_repo
        from backend.app.db.session import SessionLocal, _blacklist_to_dict
        from backend.app.models.blacklist import BlacklistEntry
        from backend.app.services.audit_service import create_audit_log
        from backend.app.vision.detector import detect_single_face
        from backend.app.vision.embedder import embed_face
        from backend.app.vision.image_io import MAX_UPLOAD_BYTES, safe_decode_upload
        from backend.app.vision.model_registry import ModelRegistry
        from backend.app.vision.preprocess import validate_image_quality
        from backend.app.vision.quality import check_consistency

        clean_name = (full_name or "").strip()
        clean_reason = (reason or "").strip()
        clean_severity = (severity or "CRITICAL").strip().upper()
        clean_category = category.strip() if category and category.strip() else None
        clean_notes = notes.strip() if notes and notes.strip() else None

        if not clean_name or len(clean_name) > 120:
            raise BlacklistEnrollmentError(400, "full_name is required and must be 1-120 characters.")
        if not clean_reason:
            raise BlacklistEnrollmentError(400, "reason is required.")
        if clean_severity not in ("HIGH", "CRITICAL"):
            raise BlacklistEnrollmentError(400, "severity must be HIGH or CRITICAL.")

        if content_type and content_type not in ("image/jpeg", "image/jpg", "image/png"):
            raise BlacklistEnrollmentError(
                400,
                f"Unsupported file type: {content_type}. Only JPEG and PNG are accepted.",
            )

        if not raw_bytes:
            raise BlacklistEnrollmentError(400, "No image file provided. Please upload a photo.")
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise BlacklistEnrollmentError(
                400,
                f"Image too large ({len(raw_bytes)} bytes). Maximum is {MAX_UPLOAD_BYTES} bytes (5 MB).",
            )

        decode_result = safe_decode_upload(raw_bytes)
        if not decode_result.ok or decode_result.image is None:
            detail_map = {
                "INVALID_IMAGE": "Image is corrupted or not a valid JPEG/PNG.",
                "OVERSIZED_IMAGE": "Image file exceeds the 5 MB limit.",
                "IMAGE_DIMENSIONS_TOO_LARGE": "Image dimensions exceed 4096px.",
            }
            raise BlacklistEnrollmentError(
                400,
                detail_map.get(decode_result.reason, f"Image validation failed: {decode_result.reason}"),
            )

        quality_result = validate_image_quality(decode_result.image)
        if not quality_result.ok:
            raise BlacklistEnrollmentError(
                422,
                f"Image quality check failed: {quality_result.reason}. Please upload a clearer, well-lit photo.",
            )

        registry = ModelRegistry.instance()
        face, reason_code = detect_single_face(decode_result.image, registry=registry)
        if face is None:
            detail_map = {
                "NO_FACE": "No face detected in the uploaded photo. Please upload a clear face photo.",
                "MULTIPLE_FACES": "Multiple faces detected. Please upload a photo containing exactly one face.",
                "FACE_TOO_SMALL": "Face is too small in the image. Please upload a closer photo.",
            }
            raise BlacklistEnrollmentError(
                422,
                detail_map.get(reason_code, f"Face detection failed: {reason_code}"),
            )

        embedding_result = embed_face(decode_result.image, face, registry=registry)
        if embedding_result is None:
            raise BlacklistEnrollmentError(
                422,
                "Could not generate face embedding. Please try a different photo.",
            )

        accepted, _rejected = check_consistency([embedding_result.vector])
        if not accepted:
            raise BlacklistEnrollmentError(
                422,
                "Embedding failed consistency check. Please try a different photo.",
            )

        settings = get_settings()

        def _persist(session: Session) -> Dict[str, Any]:
            existing_name = session.execute(
                text(
                    """
                    SELECT id, full_name
                    FROM blacklist_entries
                    WHERE status = 'ACTIVE' AND LOWER(full_name) = LOWER(:full_name)
                    LIMIT 1
                    """
                ),
                {"full_name": clean_name},
            ).fetchone()
            if existing_name is not None:
                raise BlacklistEnrollmentError(
                    409,
                    f"An active blacklist entry already exists for '{existing_name.full_name}'.",
                )

            matches = face_repo.nearest(session, accepted[0], k=3)
            for _stu_id, bl_id, sim in matches:
                if bl_id is not None and sim >= 0.80:
                    existing_bl = session.get(BlacklistEntry, bl_id)
                    existing_label = existing_bl.full_name if existing_bl else str(bl_id)
                    raise BlacklistEnrollmentError(
                        409,
                        f"Duplicate face detected: matches active blacklist entry '{existing_label}' (similarity={sim:.2f}).",
                    )

            try:
                entry = BlacklistEntry(
                    full_name=clean_name,
                    reason=clean_reason,
                    category=clean_category,
                    severity=clean_severity,
                    status="ACTIVE",
                    notes=clean_notes,
                    created_by=actor_user_id,
                )
                session.add(entry)
                session.flush()

                face_repo.add_embeddings(
                    db=session,
                    embeddings=accepted,
                    blacklist_entry_id=entry.id,
                    model_name=settings.insightface_model_name,
                    model_version="w600k_r50",
                    quality_scores=[embedding_result.quality_score],
                )
                session.commit()
                session.refresh(entry)
            except BlacklistEnrollmentError:
                session.rollback()
                raise
            except Exception:
                session.rollback()
                raise

            if actor_user_id is not None:
                create_audit_log(
                    db=session,
                    action="BLACKLIST_ENROLL",
                    entity_type="BLACKLIST",
                    actor_user_id=actor_user_id,
                    entity_id=str(entry.id),
                    ip=client_ip,
                    details={
                        "full_name": entry.full_name,
                        "severity": entry.severity,
                        "quality_score": embedding_result.quality_score,
                    },
                )

            payload = _blacklist_to_dict(entry)
            payload["embedding_count"] = len(accepted)
            payload["has_face_embedding"] = True
            payload["quality_score"] = embedding_result.quality_score
            return payload

        if db is not None:
            return _persist(db)
        with SessionLocal() as session:
            return _persist(session)

    @staticmethod
    def deactivate_blacklist(entry_id: str, db: Optional[Session] = None) -> bool:
        if db is not None:
            return deactivate_blacklist_entry(entry_id, db=db)
        return deactivate_blacklist_entry(entry_id)

    @staticmethod
    def get_recent_events(
        limit: int = 50,
        event_type: Optional[str] = None,
        camera_id: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        if event_type is None and camera_id is None and db is None:
            return get_recent_detection_events(limit)
        return get_recent_detection_events(
            limit=limit,
            event_type=event_type,
            camera_id=camera_id,
            db=db,
        )

    @staticmethod
    def get_person_tracking_history(
        person_query: str,
        db: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve sighting history from detection_events, grouped by camera,
        event_type, person, and track_id. Uses SQLAlchemy / PostgreSQL.
        """
        from backend.app.db.session import SessionLocal

        def _run(session: Session) -> List[Dict[str, Any]]:
            try:
                rows = session.execute(
                    text(
                        """
                        SELECT
                            de.camera_id::text                                  AS camera_id,
                            COALESCE(c.name, de.camera_id::text)                AS camera_name,
                            COALESCE(c.location, '')                            AS camera_location,
                            de.event_type,
                            COALESCE(s.name, b.full_name, 'Unknown Person')     AS person_name,
                            s.student_id                                        AS student_code,
                            de.track_id,
                            MIN(de.occurred_at)                                 AS first_seen,
                            MAX(de.occurred_at)                                 AS last_seen,
                            COUNT(*)                                            AS sighting_count
                        FROM detection_events de
                        LEFT JOIN cameras c ON c.id = de.camera_id
                        LEFT JOIN students s ON s.id = de.student_id
                        LEFT JOIN blacklist_entries b ON b.id = de.blacklist_entry_id
                        WHERE (
                            COALESCE(de.track_id, '') ILIKE :q
                            OR COALESCE(s.name, '') ILIKE :q
                            OR COALESCE(s.student_id, '') ILIKE :q
                            OR COALESCE(b.full_name, '') ILIKE :q
                        )
                        GROUP BY
                            de.camera_id, c.name, c.location, de.event_type,
                            s.name, b.full_name, s.student_id, de.track_id
                        ORDER BY last_seen DESC
                        """
                    ),
                    {"q": f"%{person_query}%"},
                ).fetchall()
                return [dict(r._mapping) for r in rows]
            except Exception as exc:
                logger.warning("get_person_tracking_history failed: %s", exc)
                return []

        if db is not None:
            return _run(db)
        with SessionLocal() as session:
            return _run(session)

    @staticmethod
    def get_summary(db: Optional[Session] = None) -> Dict[str, Any]:
        if db is not None:
            return get_security_summary(db=db)
        return get_security_summary()

    # --- Attendance Module Hook ---
    @staticmethod
    def on_student_observed(person_id: str, person_name: str, camera_id: str, timestamp: str):
        """
        ATTENDANCE HOOK: Teammates can connect their attendance marking here.
        Does not affect any security operations.
        """
        logger.debug(f"[Attendance Hook] Observed student {person_name} ({person_id}) at {camera_id}")

security_service = SecurityService()
